"""The stages, as a state machine on videos.stage:

    ingested -> transcribed -> found -> done
                      (any stage, 3 failures) -> failed

Each stage reads the files the previous one wrote and is safe to run twice,
so a crash, a reboot or a timeout costs the stage in progress and nothing
before it. The transcript in particular is cached on disk and never redone.
"""

import contextlib
import fcntl
import json
import traceback
from pathlib import Path

from clipper import campaign, captions, db, media, moments, postcopy, progress, render, score, stories, transcribe, trim

MAX_ATTEMPTS = 3

# A clip probes a little longer than it was cut: the container ends on a
# frame and an audio packet, not on the second.
WHOLE_SLACK = 1.0


def folder(paths, video):
    return paths["media"] / str(video["id"])


def loudness_of(paths, video):
    """Per-second loudness, measured once and kept as loudness.json. The
    audio it is measured from is deleted after transcribing, so a video
    that reaches here without either gets its audio extracted again."""
    f = folder(paths, video)
    loud_file, audio = f / "loudness.json", f / "audio.wav"
    if loud_file.exists():
        return json.loads(loud_file.read_text())
    if not audio.exists():
        media.extract_audio(video["media_path"], audio)
    frames = media.loudness_frames(audio)
    loud = media.loudness_per_second(frames)
    loud_file.write_text(json.dumps(loud))
    (f / "loudness-frames.json").write_text(json.dumps(frames))
    return loud


def frames_of(paths, video):
    """The ten-a-second readings laughter is found in (score.laughs), kept as
    loudness-frames.json beside loudness.json. A video measured before they
    were kept has neither them nor its audio: the audio is extracted once
    more, measured, and deleted again."""
    f = folder(paths, video)
    frames_file, audio = f / "loudness-frames.json", f / "audio.wav"
    if frames_file.exists():
        return json.loads(frames_file.read_text())
    had_audio = audio.exists()
    if not had_audio:
        media.extract_audio(video["media_path"], audio)
    frames = media.loudness_frames(audio)
    frames_file.write_text(json.dumps(frames))
    if not had_audio:
        audio.unlink()
    return frames


def stage_transcribe(conn, paths, cfg, video):
    f = folder(paths, video)
    audio = f / "audio.wav"
    if not audio.exists():
        media.extract_audio(video["media_path"], audio)
    t = transcribe.transcribe(audio, f / "transcript.json", cfg)
    loudness_of(paths, video)
    if cfg["fill_holes"] and t.get("provider") == "faster-whisper" and not t.get("filled"):
        t = fill_transcript(conn, paths, video, cfg, src=audio)
    # Everything later reads transcript.json and loudness.json, never the
    # audio: 155 MB for an 81-minute episode, kept for nothing.
    audio.unlink()
    db.event(conn, "transcribe", f"{len(t['words'])} words ({t['provider']} {t['model']})",
             video_id=video["id"])
    return "transcribed"


def fill_transcript(conn, paths, video, cfg, src=None, listen=None):
    """The sentences Whisper's voice filter dropped, heard again and put in
    the transcript (transcribe.fill) - once: the transcript says it was
    filled. src: the audio, or the source video when the audio is gone.
    Owner, 2026-10-23: captions "skipping sentences at a time"; clip 106 had
    24 s of talking with no caption."""
    f = folder(paths, video) / "transcript.json"
    t = json.loads(f.read_text())
    if t.get("filled"):
        return t
    if src is None and not media.is_url(video["media_path"]) and not Path(video["media_path"]).is_file():
        raise ValueError(f"video {video['id']}'s source was deleted to save space - "
                         f"its transcript cannot be listened to again")
    words, report = transcribe.fill(t["words"], frames_of(paths, video), src or video["media_path"], cfg,
                                    listen=listen)
    t = dict(t, words=words, filled=report)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(t))
    tmp.replace(f)
    db.event(conn, "transcribe", f"listened again where the talking had no words: {report['holes']} "
                                 f"stretch(es), {report['seconds']:.0f}s, {report['words']} word(s) put back"
             + (f"; {report['long_skipped']} over {transcribe.HOLE_MAX_SECONDS:.0f}s left (music, a break)"
                if report["long_skipped"] else ""), video_id=video["id"])
    return t


def spellings_of(conn, video):
    src = conn.execute("SELECT spellings FROM sources WHERE id = ?", (video["source_id"],)).fetchone()
    return json.loads(src["spellings"]) if src and src["spellings"] else []


def words_of(conn, paths, video):
    """A video's transcript words with its source's spellings applied - the
    one way every stage reads them, so what was scored is what is captioned."""
    words = json.loads((folder(paths, video) / "transcript.json").read_text())["words"]
    return transcribe.respell(words, spellings_of(conn, video))


def already_a_clip(cfg, video):
    """A video no longer than the longest clip is one somebody already cut -
    a Twitch clip is at most 60 s - so it is used whole. Choosing its "best
    35 seconds" would cut off the setup or the payoff the person picked."""
    return video["duration"] <= cfg["max_clip_seconds"] + WHOLE_SLACK


def stage_find(conn, paths, cfg, video):
    words = words_of(conn, paths, video)
    if already_a_clip(cfg, video):
        # Cut down to its moment (trim.py), or used whole when trimming is off.
        if cfg["trim_clips"]:
            start, end, why = trim.pick(words, loudness_of(paths, video), video["duration"], cfg)
            scorer = trim.SCORER
        else:
            start, end, why, scorer = 0.0, video["duration"], ["trimming is off: used whole"], "whole"
        text = "".join(w["word"] for w in words if w["start"] >= start - 0.01 and w["end"] <= end + 0.01)
        with conn:
            conn.execute("DELETE FROM clips WHERE video_id = ?", (video["id"],))
            conn.execute("DELETE FROM candidates WHERE video_id = ?", (video["id"],))
            conn.execute(
                "INSERT INTO candidates (video_id, start, end, text, score, scorer, features, "
                "reasons, selected) VALUES (?, ?, ?, ?, 100, ?, '{}', ?, 1)",
                (video["id"], start, end, text.strip(), scorer, db.as_json(why)))
        db.event(conn, "find", f"{video['duration']:.0f}s - already a clip; {clock(start)}-{clock(end)}: "
                               f"{'; '.join(why)}", video_id=video["id"])
        return "found"
    loud = loudness_of(paths, video)
    src = conn.execute("SELECT * FROM sources WHERE id = ?", (video["source_id"],)).fetchone()
    # The video's own list (pasted with its link, inbox.py) before its source's.
    own = video["hunt"] if "hunt" in video.keys() else None
    hunt = json.loads(own) if own else (json.loads(src["hunt"]) if src["hunt"] else [])
    avoid = json.loads(src["avoid"]) if src["avoid"] else []
    # The moments viewers pointed at in the video's comments (inbox.save_pins).
    pins = json.loads(video["pins"]) if "pins" in video.keys() and video["pins"] else []
    sents = moments.sentences(words, cfg["sentence_pause_seconds"])
    wins = moments.windows(sents, cfg["min_clip_seconds"], cfg["max_clip_seconds"])
    # Where each story, argument and bit starts and ends (stories.py): each
    # is a window of its own, up to story_max_seconds, and a window cutting
    # through one is skipped.
    marks, story_note = stories.read(sents, cfg, src["name"], video["title"], hunt,
                                     cache=folder(paths, video) / "stories.json")
    if marks:
        have = set(wins)
        wins += [(m["i"], m["j"]) for m in marks if (m["i"], m["j"]) not in have]
    funny = int(cfg["funny_clips_per_video"])
    frames = frames_of(paths, video) if funny > 0 else None
    scored = score.score_windows(sents, wins, words, loud, cfg, hunt, avoid, frames, pins)
    if marks:
        stories.apply(scored, marks)
    # At least one clip per topic on the campaign's list: the list is the
    # moments it says to make, so a smaller cap would silently drop some.
    chosen = moments.choose(scored, max(cfg["max_clips_per_video"], len(hunt)), cfg["min_score"],
                            hunt, funny)
    # A campaign that names its own moments for this episode is followed
    # instead: Clip's picks are kept as unselected candidates (they are what
    # learning needs) and the campaign's first batch is queued below.
    listed = campaign.entries(conn, video)
    if listed:
        chosen = []
    for c in chosen:
        if c.get("picked_for") == "funny":
            c["reasons"] = ["one of the funny picks"] + c["reasons"]
    picked = {(c["i"], c["j"]) for c in chosen}
    with conn:
        conn.execute("DELETE FROM clips WHERE video_id = ?", (video["id"],))
        conn.execute("DELETE FROM candidates WHERE video_id = ?", (video["id"],))
        for c in scored:
            first, last = sents[c["i"]]["first"], sents[c["j"]]["last"]
            # A funny pick that ends on its punchline keeps the laugh.
            tail = (min(c["laugh_tail"], moments.LAUGH_TAIL)
                    if (c["i"], c["j"]) in picked and c.get("picked_for") == "funny"
                    and c.get("laugh_tail") else 0.35)
            start, end = moments.cut_points(words, first, last, tail=tail)
            conn.execute(
                "INSERT INTO candidates (video_id, start, end, text, score, scorer, features, "
                "reasons, selected) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (video["id"], start, end, c["text"], c["score"],
                 f"{score.SCORER}+{stories.READER}" if c.get("story") else score.SCORER,
                 db.as_json(c["features"]), db.as_json(c["reasons"]),
                 1 if (c["i"], c["j"]) in picked else 0))
    if listed:
        queued = campaign.queue(conn, paths, cfg, video, first_batch=True) or campaign.queue(
            conn, paths, cfg, video, n=cfg["max_clips_per_video"])
        db.event(conn, "find", f"the campaign lists {len(listed)} moments for this episode; queued its "
                               f"first {len(queued)}. More: clipper cuts {video['id']} N", video_id=video["id"])
        return "found"
    covered = sorted({t for c in chosen for t in c["topics"]})
    missing = [t["name"] for t in hunt if t["name"] not in covered]
    funnies = sum(1 for c in chosen if c.get("picked_for") == "funny")
    db.event(conn, "find", f"{len(sents)} sentences, {len(scored)} candidate windows, "
                           f"{len(chosen)} chosen (min score {cfg['min_score']})"
                           + (f"; campaign topics clipped: {', '.join(covered) or 'none'}" if hunt else "")
                           + (f"; not found: {', '.join(missing)}" if missing else "")
                           + (f"; funny: {funnies} of {funny} "
                              f"({len(score.laughs(words, frames))} laughs heard)" if funny else "")
                           + f"; {story_note}"
                           + (f"; {sum(1 for c in chosen if c.get('story'))} chosen are marked moments"
                              if marks else ""),
             video_id=video["id"])
    return "found"


def clip_ass(cfg, src, c, words, conn):
    """(subtitle file text, cutlist row, hook) for one moment - the one way a clip's
    subtitles are written, for a full cut and for new subtitles alone."""
    cut = conn.execute("SELECT * FROM cutlist WHERE id = ?", (c["cut_id"],)).fetchone() if c["cut_id"] else None
    scfg = render.source_cfg(cfg, src)
    hook = cut["hook"] if cut and cut["hook"] else None
    top = render.hook_top(render.check_watermark(src["watermark"], scfg) if src["watermark"] else None) \
        if hook else captions.HOOK_TOP
    return captions.build(words, c["start"], c["end"], cfg["caption_style"],
                          cfg["caption_uppercase"], cfg["caption_max_words"],
                          cfg["caption_max_chars"], hook=hook, hook_top=top), cut, hook


def cut_clip(cfg, video, src, c, words, out, conn, progress=None):
    """Render one chosen moment to `out` and return its meta - the one way a
    clip is cut, for the first render and for recut() alike. A copy without
    subtitles is kept beside it (render.clean_path), so fixing a subtitle
    later redoes the subtitles only."""
    ass, cut, hook = clip_ass(cfg, src, c, words, conn)
    if not media.is_url(video["media_path"]) and not Path(video["media_path"]).is_file():
        raise ValueError(f"video {video['id']}'s source was deleted to save space (clipper cleanup "
                         f"--sources) - add the video again to cut more from it")
    info = render.render(video["media_path"], out, c["start"], c["end"], ass,
                         render.source_cfg(cfg, src), watermark=src["watermark"], clean=True,
                         progress=progress)
    return {"source": src["name"], "rights": src["rights"], "evidence": src["evidence"],
            "watermark": Path(src["watermark"]).name if src["watermark"] else None,
            "hook": hook, "campaign_key": cut["key"] if cut else None,
            "framing": info.get("framing"),
            "attribution": src["attribution"], "video_title": video["title"],
            "origin": video["origin"], "start": c["start"], "end": c["end"],
            "score": c["score"], "scorer": c["scorer"],
            "features": json.loads(c["features"]), "reasons": json.loads(c["reasons"]),
            "text": c["text"], "width": info["width"], "height": info["height"],
            "duration": info["duration"]}


def clip_words(conn, paths, video, clip):
    """The words a clip's captions are made from: the owner's own, when they
    corrected them by hand, else the transcript with the source's spellings."""
    own = json.loads(clip["subtitles"]) if clip["subtitles"] else None
    return own or words_of(conn, paths, video)


def _clip_parts(conn, clip_id):
    clip = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
    if not clip:
        raise ValueError(f"no clip {clip_id}")
    video = conn.execute("SELECT * FROM videos WHERE id = ?", (clip["video_id"],)).fetchone()
    c = conn.execute("SELECT * FROM candidates WHERE id = ?", (clip["candidate_id"],)).fetchone()
    return clip, video, c


def subtitle_lines(conn, paths, cfg, clip_id):
    """(lines, edited) - the clip's captions as they are burned in, one per
    line, and whether they are the owner's own."""
    clip, video, c = _clip_parts(conn, clip_id)
    return (captions.lines(clip_words(conn, paths, video, clip), c["start"], c["end"],
                           cfg["caption_max_words"], cfg["caption_max_chars"]),
            bool(clip["subtitles"]))


def spread(text, start, end):
    """A corrected caption's words over the time its line was on screen, each
    for a share of it as long as the word - so a fixed line keeps its place in
    the clip whatever its words now are."""
    ws = text.split()
    if not ws:
        return []
    total = sum(len(w) + 1 for w in ws)
    out, t = [], start
    for w in ws:
        d = (end - start) * (len(w) + 1) / total
        out.append({"word": w, "start": round(t, 3), "end": round(t + d, 3)})
        t += d
    return out


SUBTITLE_LINES_MAX = 400
SUBTITLE_LINE_CHARS = 120


def set_subtitles(conn, paths, cfg, clip_id, texts=None, reset=False, remake=True):
    """The owner's corrected captions, one text per line subtitle_lines() gave,
    in order; an empty one removes that caption. Saved on the clip and the
    clip cut again with them. reset=True goes back to the transcript. Owner,
    2026-10-12: "a text box of all the subtitles... fix them manually...
    remake video". remake=False saves them and leaves the video as it is
    (owner, 2026-10-20: "make the changes be save able without having to
    remake the entire video"); the clip cannot be approved until it is
    remade, or it would post without them."""
    clip, video, c = _clip_parts(conn, clip_id)
    _postable(conn, clip)
    if reset:
        with conn:
            conn.execute("UPDATE clips SET subtitles = NULL WHERE id = ?", (clip_id,))
        return recut(conn, paths, cfg, clip_id)
    lines, _edited = subtitle_lines(conn, paths, cfg, clip_id)
    texts = [str(t if t is not None else "").strip() for t in (texts or [])]
    if len(texts) != len(lines):
        raise ValueError(f"this clip has {len(lines)} captions and {len(texts)} lines came back - "
                         f"keep one line per caption, in order (leave a line empty to remove "
                         f"that caption)")
    if len(texts) > SUBTITLE_LINES_MAX or any(len(t) > SUBTITLE_LINE_CHARS for t in texts):
        raise ValueError(f"a caption line is limited to {SUBTITLE_LINE_CHARS} characters")
    if texts != [l["text"] for l in lines]:
        own = []
        for line, text in zip(lines, texts):
            own += spread(text, c["start"] + line["start"], c["start"] + line["end"])
        with conn:
            conn.execute("UPDATE clips SET subtitles = ? WHERE id = ?", (json.dumps(own), clip_id))
        if not remake:
            meta = dict(json.loads(clip["meta"]), subtitles_pending=True)
            with conn:
                conn.execute("UPDATE clips SET meta = ? WHERE id = ?", (db.as_json(meta), clip_id))
    if not remake:
        return None
    return recut(conn, paths, cfg, clip_id)


def _postable(conn, clip):
    """Refuse once the clip is out anywhere: what is posted and the file must match."""
    if clip["status"] not in ("rendered", "approved") or conn.execute(
            "SELECT 1 FROM publications WHERE clip_id = ? AND status = 'posted'", (clip["id"],)).fetchone():
        raise ValueError(f"clip {clip['id']} is already posted - a posted video cannot change")


class Remaking(ValueError):
    """Another remake of this clip is running."""


@contextlib.contextmanager
def one_remake(clip_path, clip_id):
    """Only one remake of a clip at a time. Two at once write the same
    NN.recut.part.mp4, and the one that finishes first moves it away from
    under the other: "Unable to re-open 07.recut.part.mp4 output file for
    shifting data ... Error writing trailer" (owner's Change length,
    2026-11-10; reproduced by running two at once). The lock is the
    operating system's on NN.lock, so it goes with the process holding it,
    however that process ends. Held already by this process, it is not
    taken twice (retime holds it around its own recut)."""
    lock_path = Path(clip_path).with_suffix(".lock")
    key = str(lock_path.resolve())
    if key in _HELD:
        yield
        return
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Remaking(f"clip {clip_id} is already being remade - wait for that to finish "
                           f"(a minute or two), then try again") from None
        _HELD.add(key)
        try:
            yield
        finally:
            _HELD.discard(key)
            fcntl.flock(f, fcntl.LOCK_UN)


_HELD = set()


def recut(conn, paths, cfg, clip_id):
    """Cut a clip again, same moment and same number, with the source's
    spellings as they are now. Owner, 2026-10-09: the subtitles burned into a
    clip said "Amber Woolf" after the post text was fixed to Wolves. Refused
    once it is posted anywhere: what is out there and the file must match."""
    clip = conn.execute("SELECT path FROM clips WHERE id = ?", (clip_id,)).fetchone()
    if not clip:
        return _recut(conn, paths, cfg, clip_id)          # says there is no such clip
    with one_remake(clip["path"], clip_id):
        return _recut(conn, paths, cfg, clip_id)


def _recut(conn, paths, cfg, clip_id):
    clip, video, c = _clip_parts(conn, clip_id)
    _postable(conn, clip)
    src = conn.execute("SELECT * FROM sources WHERE id = ?", (video["source_id"],)).fetchone()
    out = Path(clip["path"])
    # The owner's corrected subtitles when there are any (set_subtitles).
    words = clip_words(conn, paths, video, clip)
    clean = render.clean_path(out)
    # What the page waiting on this shows: the step, and how far ffmpeg has
    # got (progress.py - owner, 2026-10-22: "a percentage or something").
    with progress.Progress(out, c["end"] - c["start"]) as shown:
        if clean.is_file():
            # Only the subtitles change, so only they are redone - onto the copy
            # kept without them. Everything else in meta is still true.
            ass, _cut, _hook = clip_ass(cfg, src, c, words, conn)
            info = render.burn(clean, out, ass, render.source_cfg(cfg, src), progress=shown)
            meta = json.loads(clip["meta"])
            meta.pop("subtitles_pending", None)
            meta.update(width=info["width"], height=info["height"], duration=info["duration"])
            how = "subtitles only"
        else:
            # A clip made before copies were kept: cut whole, which keeps one now.
            tmp = out.with_name(out.stem + ".recut" + out.suffix)
            meta = cut_clip(cfg, video, src, c, words, tmp, conn, progress=shown)
            tmp_clean = render.clean_path(tmp)
            if tmp_clean.is_file():
                tmp_clean.replace(clean)
            # Everything the render wrote beside the video - the subtitle file too -
            # takes the clip's own name, or the old subtitles stay on disk as the
            # clip's and a stray 05.recut.ass is left behind (found by the test).
            for f in list(out.parent.glob(tmp.stem + ".*")):
                f.replace(out.with_suffix(f.suffix))
            how = "whole"
    meta["text"] = transcribe.respell_text(c["text"], spellings_of(conn, video))
    out.with_suffix(".json").write_text(json.dumps(meta, indent=1))
    with conn:
        conn.execute("UPDATE clips SET meta = ? WHERE id = ?", (db.as_json(meta), clip_id))
    db.event(conn, "render", f"clip {clip['rank']} recut ({how}) with "
             + ("your corrected subtitles" if clip["subtitles"] else "the current spellings"),
             video_id=video["id"], clip_id=clip_id)
    return meta


# CHANGING A CLIP'S LENGTH (owner, 2026-11-04: "some of these clips end a
# couple seconds too early or too late sometimes. Is there anyway i can change
# the length of the video inside the village?"). The moment's start and end
# move by what the owner asks, within the source video, and the clip is cut
# again whole from the source - the copy kept without subtitles has the old
# length, so it cannot be reused. The owner's corrected subtitles are kept for
# the part they cover; the transcript captions what is added. Refused once
# posted anywhere, like every change to a clip.
LENGTH_MIN_SECONDS = 5.0
LENGTH_MAX_SECONDS = 180.0


def retime(conn, paths, cfg, clip_id, start_by=0.0, end_by=0.0):
    """Move a clip's start and end by start_by / end_by seconds (negative is
    earlier) and cut it again. Returns (start, end) on the source's clock.
    One at a time per clip, from reading its times to the new cut."""
    clip = conn.execute("SELECT path FROM clips WHERE id = ?", (clip_id,)).fetchone()
    if not clip:
        return _retime(conn, paths, cfg, clip_id, start_by, end_by)          # says there is no such clip
    with one_remake(clip["path"], clip_id):
        return _retime(conn, paths, cfg, clip_id, start_by, end_by)


def _retime(conn, paths, cfg, clip_id, start_by, end_by):
    clip, video, c = _clip_parts(conn, clip_id)
    _postable(conn, clip)
    start, end = round(c["start"] + float(start_by), 2), round(c["end"] + float(end_by), 2)
    if start < 0:
        raise ValueError(f"the clip cannot start before the video does - it starts "
                         f"{clock(c['start'])} in, so at most {c['start']:.1f}s earlier")
    if video["duration"] and end > video["duration"]:
        raise ValueError(f"the clip cannot end after the video does - "
                         f"at most {video['duration'] - c['end']:.1f}s later")
    if not LENGTH_MIN_SECONDS <= end - start <= LENGTH_MAX_SECONDS:
        raise ValueError(f"a clip is {LENGTH_MIN_SECONDS:g} seconds to {LENGTH_MAX_SECONDS / 60:g} minutes "
                         f"long - that would make it {end - start:.1f}s")
    if (start, end) == (c["start"], c["end"]):
        return start, end
    # Only shorter: the clip and its copy without subtitles are trimmed as
    # they are, in a second or two (render.trim). Anything trim cannot do
    # exactly is cut again whole below, as before.
    why_whole = None
    if start >= c["start"] and end <= c["end"]:
        try:
            return _trim(conn, clip, video, c, start, end)
        except render.CannotTrim as exc:
            why_whole = str(exc)
    if not media.is_url(video["media_path"]) and not Path(video["media_path"]).is_file():
        raise ValueError(f"video {video['id']}'s source was deleted to save space (clipper cleanup "
                         f"--sources) - add the video again to change this clip's length")
    own = json.loads(clip["subtitles"]) if clip["subtitles"] else None
    if own:
        # The owner's words for the stretch they fixed, the transcript's for
        # anything now added either side of it.
        added = [w for w in words_of(conn, paths, video)
                 if w["start"] < c["start"] or w["start"] >= c["end"]]
        own = sorted(added + own, key=lambda w: w["start"])
    out = Path(clip["path"])
    clean = render.clean_path(out)
    kept = clean.with_name(clean.stem + ".old.mp4")
    if clean.is_file():
        clean.replace(kept)                 # recut() then cuts whole, and keeps a new one
    before = (c["start"], c["end"], clip["subtitles"])
    with conn:
        conn.execute("UPDATE candidates SET start = ?, end = ? WHERE id = ?", (start, end, c["id"]))
        conn.execute("UPDATE clips SET start = ?, end = ?, subtitles = ? WHERE id = ?",
                     (start, end, json.dumps(own) if own else clip["subtitles"], clip_id))
    try:
        recut(conn, paths, cfg, clip_id)
    except Exception:
        # Nothing half-changed: the old times, words and copy go back.
        with conn:
            conn.execute("UPDATE candidates SET start = ?, end = ? WHERE id = ?", (before[0], before[1], c["id"]))
            conn.execute("UPDATE clips SET start = ?, end = ?, subtitles = ? WHERE id = ?",
                         (before[0], before[1], before[2], clip_id))
        if kept.is_file() and not clean.is_file():
            kept.replace(clean)
        raise
    kept.unlink(missing_ok=True)
    db.event(conn, "render", f"clip {clip['rank']} re-timed: {clock(start)}-{clock(end)} "
             f"({end - start:.1f}s, was {c['end'] - c['start']:.1f}s)"
             + (f" - cut again whole: {why_whole}" if why_whole else ""), video_id=video["id"], clip_id=clip_id)
    return start, end


def _trim(conn, clip, video, c, start, end):
    """A clip made shorter by trimming its video and its copy without
    subtitles as they are - the subtitles burned in stay right, because the
    picture under them is the same (owner, 2026-12-02). Both files are
    trimmed before either is put in place, so a refusal changes nothing."""
    out = Path(clip["path"])
    clean = render.clean_path(out)
    if not (out.is_file() and clean.is_file()):
        raise render.CannotTrim("the clip or its copy without subtitles is not on disk")
    offset, duration = round(start - c["start"], 3), round(end - start, 3)
    with progress.Progress(out, duration) as shown:
        shown.step("trimming the clip")
        new = render.trim(out, offset, duration)
        try:
            new_clean = render.trim(clean, offset, duration)
        except Exception:
            new.unlink(missing_ok=True)
            raise
        new.replace(out)
        new_clean.replace(clean)
    info = media.probe(out)
    meta = dict(json.loads(clip["meta"]), start=start, end=end, duration=info["duration"])
    out.with_suffix(".json").write_text(json.dumps(meta, indent=1))
    with conn:
        conn.execute("UPDATE candidates SET start = ?, end = ? WHERE id = ?", (start, end, c["id"]))
        conn.execute("UPDATE clips SET start = ?, end = ?, meta = ? WHERE id = ?",
                     (start, end, db.as_json(meta), clip["id"]))
    db.event(conn, "render", f"clip {clip['rank']} trimmed to {clock(start)}-{clock(end)} "
             f"({end - start:.1f}s, was {c['end'] - c['start']:.1f}s) - no re-encode",
             video_id=video["id"], clip_id=clip["id"])
    return start, end


def stage_render(conn, paths, cfg, video):
    words = words_of(conn, paths, video)
    src = conn.execute("SELECT * FROM sources WHERE id = ?", (video["source_id"],)).fetchone()
    # ties broken by the order they were queued: a campaign's moments all score
    # 100, and its own order ("start with these 6") is the order they are made
    picked = conn.execute("SELECT * FROM candidates WHERE video_id = ? AND selected = 1 "
                          "ORDER BY score DESC, id", (video["id"],)).fetchall()
    out_dir = paths["clips"] / str(video["id"])
    for c in picked:
        if conn.execute("SELECT 1 FROM clips WHERE candidate_id = ?", (c["id"],)).fetchone():
            continue
        # The next free number, not the position in this list: a clip added
        # later (a remake of a trending moment) would otherwise be handed a
        # number already on disk and overwrite that clip's file.
        rank = conn.execute("SELECT COALESCE(MAX(rank), 0) + 1 FROM clips WHERE video_id = ?",
                            (video["id"],)).fetchone()[0]
        out = out_dir / f"{rank:02d}.mp4"
        meta = cut_clip(cfg, video, src, c, words, out, conn)
        out.with_suffix(".json").write_text(json.dumps(meta, indent=1))
        with conn:
            conn.execute("INSERT INTO clips (video_id, candidate_id, rank, path, start, end, score, "
                         "meta, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (video["id"], c["id"], rank, str(out), c["start"], c["end"], c["score"],
                          db.as_json(meta), db.now()))
        db.event(conn, "render", f"clip {rank}: {c['start']:.1f}-{c['end']:.1f}s, score {c['score']}",
                 video_id=video["id"])
        # Its title, caption and tags, drafted now so they can be read before
        # approving. Never fails the render: postcopy falls back to a plain
        # draft on its own, and anything else is a warning, not a lost clip.
        try:
            clip_id = conn.execute("SELECT id FROM clips WHERE candidate_id = ?", (c["id"],)).fetchone()[0]
            postcopy.write(conn, cfg, clip_id)
        except Exception as exc:
            db.event(conn, "copy", f"no draft for clip {rank}: {exc}", level="warn", video_id=video["id"])
    write_summary(conn, out_dir, video)
    return "done"


def clock(seconds):
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def write_summary(conn, out_dir, video):
    """clips/<video>/README.md - Phase 1's review screen, until the Deck has one."""
    rows = conn.execute("SELECT * FROM clips WHERE video_id = ? ORDER BY rank", (video["id"],)).fetchall()
    out = [f"# Clips from: {video['title']}", "", f"Source file: {video['origin']}", ""]
    if not rows:
        out.append("No moment scored above the minimum. Lower min_score, or this video "
                   "may not have one.")
    for r in rows:
        m = json.loads(r["meta"])
        out += [f"## CLIP #{r['rank']} - score {r['score']:.0f}/100",
                f"- file: {Path(r['path']).name}",
                f"- timestamp: {clock(r['start'])}-{clock(r['end'])} ({r['end'] - r['start']:.0f}s)",
                f"- why: {'; '.join(m['reasons']) or 'no single strong feature'}",
                f"- says: \"{m['text'][:280]}{'...' if len(m['text']) > 280 else ''}\"", ""]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "README.md").write_text("\n".join(out) + "\n")


STAGES = {"ingested": stage_transcribe, "transcribed": stage_find, "found": stage_render}


def advance(conn, paths, cfg, video):
    """Run one video forward until done or a stage fails."""
    while video["stage"] in STAGES:
        stage = video["stage"]
        try:
            nxt = STAGES[stage](conn, paths, cfg, video)
            with conn:
                conn.execute("UPDATE videos SET stage = ?, error = NULL, attempts = 0, "
                             "updated_at = ? WHERE id = ?", (nxt, db.now(), video["id"]))
        except Exception as exc:
            attempts = video["attempts"] + 1
            dead = attempts >= MAX_ATTEMPTS
            with conn:
                conn.execute("UPDATE videos SET attempts = ?, error = ?, stage = ?, updated_at = ? "
                             "WHERE id = ?", (attempts, f"{stage}: {exc}"[:1000],
                                              "failed" if dead else stage, db.now(), video["id"]))
            db.event(conn, stage, f"{exc}\n{traceback.format_exc(limit=3)}"[:2000], level="error",
                     video_id=video["id"])
            return False
        video = conn.execute("SELECT * FROM videos WHERE id = ?", (video["id"],)).fetchone()
    return video["stage"] == "done"


def refind(conn, video_id):
    """Send a video back to be searched again - after a campaign's list is set,
    say. Refused once it has clips: finding again deletes and renumbers them,
    and an approved or posted clip must keep its number and its file."""
    v = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
    if not v:
        raise ValueError(f"no video {video_id}")
    n = conn.execute("SELECT COUNT(*) FROM clips WHERE video_id = ?", (video_id,)).fetchone()[0]
    if n:
        raise ValueError(f"video {video_id} already has {n} clip(s); finding again would renumber "
                         f"them. Use `remake` for one more moment instead")
    if not (v["stage"] in ("found", "done") or (v["stage"] == "failed"
                                                and (v["error"] or "").startswith("found"))):
        raise ValueError(f"video {video_id} is at {v['stage']} - it has not been searched yet, "
                         f"`run` will search it with the current list")
    with conn:
        conn.execute("UPDATE videos SET stage = 'transcribed', attempts = 0, error = NULL, "
                     "updated_at = ? WHERE id = ?", (db.now(), video_id))
    return conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()


class Busy(RuntimeError):
    pass


def forget(conn, paths, video_id, including_posted=False):
    """Remove a video and everything made from it - a test run, a wrong
    upload - so its clips stop appearing for review. Clips, candidates,
    drafts, verdicts and publication records go, with the files on disk.
    What was spent stays in the ledger and the event log keeps its history:
    those are records of what happened, not of what is waiting.

    A clip that went out is refused unless asked for, because this is the
    only record Clip has of that post - and forgetting it here does not take
    it down there. Returns (title, clips removed, [posted urls])."""
    import shutil
    v = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
    if not v:
        raise ValueError(f"no video {video_id}")
    posted = [p["url"] or f"clip {p['rank']} on {p['platform']}" for p in conn.execute(
        "SELECT c.rank, p.platform, p.url FROM publications p JOIN clips c ON c.id = p.clip_id "
        "WHERE c.video_id = ? AND p.status = 'posted'", (video_id,))]
    if posted and not including_posted:
        raise ValueError(f"video {video_id} has {len(posted)} posted clip(s): {', '.join(posted)}. "
                         f"Forgetting them does not take them down. Add --including-posted to go ahead")
    paths["lock"].parent.mkdir(parents=True, exist_ok=True)
    with open(paths["lock"], "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Busy("a Clipper run is in progress - forget it when the run has finished")
        clips = "SELECT id FROM clips WHERE video_id = ?"
        n = conn.execute("SELECT COUNT(*) FROM clips WHERE video_id = ?", (video_id,)).fetchone()[0]
        with conn:
            for table in ("publications", "reviews", "post_copy"):
                conn.execute(f"DELETE FROM {table} WHERE clip_id IN ({clips})", (video_id,))
            conn.execute(f"UPDATE trending_clips SET remade_clip_id = NULL WHERE remade_clip_id IN ({clips})",
                         (video_id,))
            conn.execute("UPDATE trending_clips SET match_video_id = NULL, match_start = NULL, "
                         "match_end = NULL, match_score = NULL, match_text = NULL WHERE match_video_id = ?",
                         (video_id,))
            conn.execute("DELETE FROM clips WHERE video_id = ?", (video_id,))
            conn.execute("DELETE FROM candidates WHERE video_id = ?", (video_id,))
            # The Dropbox file stays marked as picked up: forgetting a test
            # video must not make the next pickup bring it straight back.
            conn.execute("UPDATE pickups SET video_id = NULL, detail = 'forgotten' WHERE video_id = ?",
                         (video_id,))
            conn.execute("DELETE FROM videos WHERE id = ?", (video_id,))
        for folder in (paths["media"] / str(video_id), paths["clips"] / str(video_id)):
            shutil.rmtree(folder, ignore_errors=True)
    db.event(conn, "forget", f"forgot video {video_id} ({v['title']}): {n} clip(s)"
             + (f", {len(posted)} of them posted" if posted else ""))
    return v["title"], n, posted


UNFINISHED = "SELECT * FROM videos WHERE stage NOT IN ('done', 'failed')"


def unfinished(conn):
    """Videos a run would advance - one definition, for run() and the timer."""
    return conn.execute(UNFINISHED + " ORDER BY id").fetchall()


def run(conn, paths, cfg, video_id=None):
    """Advance every unfinished video. One run at a time: two transcribers on
    a one-CPU droplet is two slow ones and an out-of-memory kill."""
    paths["lock"].parent.mkdir(parents=True, exist_ok=True)
    with open(paths["lock"], "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Busy("another Clipper run is in progress")
        q, args = UNFINISHED, ()
        if video_id is not None:
            q, args = "SELECT * FROM videos WHERE id = ?", (video_id,)
        results = {}
        for v in conn.execute(q + " ORDER BY id", args).fetchall():
            results[v["id"]] = advance(conn, paths, cfg, v)
        return results
