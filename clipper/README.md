# Clip — Phase 1, plus Spotter

The agent is **Clip**; its code is the `clipper` package. Its research
assistant is **Spotter**. Both live in Clip's studio in the village, north of
the town square between Emily and Fury.

Permitted long video in, captioned 9:16 shorts out, saved on the droplet.
The whole plan, including why it is built this way, is in
[DESIGN.md](DESIGN.md).

What it does today, per video:

1. **Rights gate.** Refuses any video whose source has no named permission
   and written evidence.
2. **Transcribe** locally (faster-whisper `base.en`, word timestamps, $0).
   The result is cached, so it is never redone.
3. **Find moments.** Tries every whole-sentence window 20–60 s long, scores
   each on 8 measured features, and keeps the best 5 that don't overlap.
4. **Render** each clip: 1080x1920, captions burned in with the spoken word
   highlighted, loudness evened out.
5. **Write a review sheet**, `clips/<video>/README.md`: score, timestamps,
   why each clip was chosen, and what it says.

## Install on the droplet (once)

```
cd /root/ecosystem && git pull && apt-get install -y python3-venv && python3 -m venv clipper/.venv && clipper/.venv/bin/pip install -r clipper/requirements.txt
```

The first `run` also downloads the speech model (about 140 MB, once).

## Try it on a public-domain recording

This makes a 5-minute test video from a LibriVox reading (public domain) and
runs it through everything:

```
cd /root/ecosystem && curl -sL -o /tmp/story.mp3 https://archive.org/download/short_stories14_librivox/peach_blossom_shangri_la_Tao_ps_64kb.mp3 && ffmpeg -v error -y -f lavfi -i testsrc2=size=1280x720:rate=30 -i /tmp/story.mp3 -shortest -c:v libx264 -preset ultrafast -c:a aac /tmp/story.mp4 && clipper/.venv/bin/python -m clipper source add librivox --rights public-domain --evidence "LibriVox: all recordings are public domain" && clipper/.venv/bin/python -m clipper ingest librivox /tmp/story.mp4 && nice -n 19 clipper/.venv/bin/python -m clipper run && clipper/.venv/bin/python -m clipper clips
```

## Your own videos

Add the source once, with the evidence that you may use it:

```
cd /root/ecosystem && clipper/.venv/bin/python -m clipper source add mychannel --rights own --evidence "my channel: youtube.com/@..."
```

The `--rights` options are `own`, `permission` (a campaign or a written
OK), `cc-by`, `cc-by-sa` (both need `--attribution`), and `public-domain`.

Then ingest a file on the droplet, or an https link the rights holder gave
you, and run:

```
cd /root/ecosystem && clipper/.venv/bin/python -m clipper ingest mychannel /root/videos/episode12.mp4 --title "Episode 12" && nice -n 19 clipper/.venv/bin/python -m clipper run
```

Your own YouTube uploads can be downloaded from YouTube Studio (open the
video's menu, then Download). Clipper does not download from YouTube itself,
because YouTube's terms forbid it (DESIGN.md §17).

## Spotter, the research assistant

Spotter finds the top creators who are trending, the moments of theirs that
other people's clips are getting views on right now, and whether that
moment is in footage Clip is allowed to cut. It never reposts anyone's clip.
It tells Clip which moment to cut from your permitted source.

**1. A free YouTube API key (once).** In the Google Cloud console, create a
project, open APIs & Services → Library, and enable **YouTube Data API
v3**. Then go to Credentials → Create credentials → API key. Put it on the
droplet (it is never shown):

```
cd /root/ecosystem && python3 scripts/set-credential.py clip YOUTUBE_API_KEY
```

**2. Link permitted sources to the creator's channel.** Spotter can only
remake moments from creators whose source has a channel ID. The ID starts
with `UC`; find it on the channel page under About → Share → Copy channel
ID.

```
cd /root/ecosystem && python3 -m clipper source channel mysource --channel UCxxxxxxxxxxxxxxxxxxxxxx
```

**3. Research.** Use **Research now** in Clip's studio, or run:

```
cd /root/ecosystem && python3 -m clipper spot && python3 -m clipper trends
```

`trends` marks each trending clip with what Clip can do about it:
- **in your footage**: `python3 -m clipper remake <id>` (or the button)
  cuts Clip's own version;
- **not in the footage ingested yet**: ingest that stream or video first;
- **no permission**: a lead, and usually the creator runs a clipping
  campaign you can join.

A run uses about 800 of the free 10,000 daily YouTube units, and it stops
itself at 3,000.

## Complete thoughts (2026-10-22)

The scorer measures a clip; it cannot tell that someone is leading up to a
story, or that the argument is not over. So before choosing, Clip has the
transcript read 15 minutes at a time by **Sonnet on your Claude plan**
(`clip` in `tasks/engines.json`, no cost per read), which marks where each
story, argument, hot take and funny bit starts and ends. Code then:

* makes each marked moment a clip candidate, up to `story_max_seconds`
  (90) - other clips still stop at `max_clip_seconds` (60);
* adds points for how good the model rated it (`stories.BONUS_*`);
* skips any window that starts or ends inside a marked moment ("cuts into
  a story") - the cut-off clip.

The marks are kept in `media/<video>/stories.json`, so `refind` asks
nothing again. When the plan will not answer, the video is clipped by
score alone and the find event in `status` says so. `"story_reading": false`
in `config.json` turns it off.

**Write hooks** asks the plan too, with a web search: what is being said
this week about the people and teams in the title, plus the arguments these
shows always have (Jordan vs LeBron, rings, this era against back then, the
hosts' playing days). If the plan cannot answer, the cheap model writes
them as before, without searching, and the note under the box says which.

## Captions that skip sentences (2026-10-23)

Whisper's voice filter drops crosstalk: on clip 106, 24 seconds of talking
had no captions. After each transcript Clip now finds every stretch as loud
as the talking with no word in it, listens to it again on its own (no voice
filter, not carrying on from the sentence before) and puts back the words
it is sure of (`transcribe.fill`, `"fill_holes"` in config). Stretches over
60 s are left (music, a break).

    python -m clipper holes CLIP --listen     where a clip's captions go quiet, and what is said there
    python -m clipper fill VIDEO --recut      put a video's dropped sentences back, and in its clips

## Change length (2026-12-02)

Each clip card's **Change length** moves its start and end by 0.5 or 2
seconds. Making a clip **shorter** trims its video and its copy without
subtitles as they are - no re-encode, a second or two - because every clip
has a keyframe every half second (`render.KEYFRAME_EVERY`). Making it
longer, or moving the start of a clip made before 2026-12-02, cuts it again
whole from the original video (minutes on the droplet); after that it has
the keyframes too. One remake of a clip runs at a time.

## Approving and posting

Every clip gets its words when it is rendered: a title, a caption and
hashtags, drafted by a model from the clip's own transcript. Code refuses
a title with a number the clip never says, cuts everything to each
platform's limits, and adds your source's required tags and credit line to
every post. With no model available (no key, or today's $1 spent), the draft
is the clip's first sentence.

In Clip's studio each clip card shows those words, with four buttons:
- **Approve & post** posts it to YouTube, and sets up TikTok for you to post.
- **Edit text** lets you write the words yourself (they're never
  overwritten).
- **New draft** asks the model for another.
- **Reject** asks why, and keeps the reason so Clip can learn from it.

A campaign's rules (required tags, and a credit line such as "Clip from
@creator") are set once per source:

```
cd /root/ecosystem && python3 -m clipper source rules mysource --tags "#clipping #creatorname" --credit "Clip from @creatorname"
```

A campaign that requires a watermark (Curious Mike's "YT: @mpj") gets its
PNG set once, from a file or an https link, and Clip burns it into every clip
from that source, first frame to last, at its own shape and colour:

```
cd /root/ecosystem && clipper/.venv/bin/python -m clipper source rules curious-mike --watermark "https://...watermark.png"
```

It goes centred near the top (`watermark_top`, 300 of 1920 px), under the
status bar and TikTok's tabs and far above the captions. Clip refuses a
spot where anything would cover it, and a clip is never rendered without
it: if the file goes missing, the render fails instead.

Every caption asks the viewer a question, because comments are what the
campaigns are judged on. A draft without one gets "Agree or disagree?".

The watermark must have a transparent background. The image on a
guidelines web page is often a flattened copy on a white canvas: Curious
Mike's Notion image is one, and would put a white box over every clip. Clip
refuses a PNG without transparency. If the campaign can't supply one,
`--cut-out-white` keeps its pixels and removes only the white canvas
(`clipper/cutout.py`). Over white, the result matches the supplied file to
within one level on every pixel. It is not retyped, which the rules forbid.
`--watermark-top` sets where it sits for that source. For Curious Mike that
is 880, on the guest's black shirt, where the white lettering reads.

A campaign's list of moments to hunt for goes in `--hunt`, in the
campaign's order. Each topic gets its own clip before the rest are chosen
by score. `--spell` fixes the names Whisper mishears ("tray" for Trae,
"nicks" for Knicks), in the captions and in the topic search. Both are set
per source. If a video was already searched before the list was set,
`refind VIDEO` searches it again (only before it has clips). The find
event in `status` names any topic it could not find:

```
cd /root/ecosystem && clipper/.venv/bin/python -m clipper source rules curious-mike --hunt "Knicks: knicks, nicks, chant; Pat Beverley: pat bev, beverley" --spell "Trae Young: try young; Knicks: nicks"
```

What a source's clips must stay away from goes in `--avoid`. Sponsor reads
("use code", "brought to you by", "first deposit"...) are always skipped, for
every source; the list adds your own. A skipped moment stays a candidate at
score 0, with the reason, so the studio can say why it was passed over.
Whole words only: "bet" does not skip "better".

```
cd /root/ecosystem && clipper/.venv/bin/python -m clipper source rules gils-arena --avoid "politics, ex-wife"
```

A Dropbox share link can be passed to `ingest` as it is. Clip swaps `dl=0`
for `dl=1` to get the file rather than the preview page. It refuses folder
links, because they download as a zip.

Footage too big for the disk stays where it is with `--remote`. Curious
Mike's episodes are 27 GB of 4K each, and the droplet has about 44 GB free.
With `--remote`, the audio is streamed once for the transcript, and each
clip reads only its own seconds, using range requests:

```
cd /root/ecosystem && clipper/.venv/bin/python -m clipper ingest curious-mike "DROPBOX_LINK" --remote --title "Trae Young"
```

Measured 2026-09-29 on the real episode, on one core: a 30-second clip from
minute 50 took 80 s, and nothing was stored but the clip. The certificate
is checked on every read (ffmpeg skips this check unless told), and a server
that ignores range requests is refused, because it would give broken clips
rather than an error. If the campaign removes the link, clips from that
video can no longer be made.

**TikTok** has no automatic posting yet: that needs an approved TikTok
developer app, which needs a website and a review. Until then an approved
clip shows **Download**, **Copy caption** and **Mark posted**. Marking it
posted means it's never offered again.

## Posting to YouTube (one-time setup)

Use the same Google Cloud project as Spotter's key.

1. **Menu → Google Auth Platform.**
   - **Branding** (or *Get started*): the app name is `Clip`, and both
     emails are yours.
   - **Audience**: choose *External*, then **Publish app** so it reads *In
     production*. While it stays in *Testing*, Google ends the sign-in every
     7 days.
2. **Google Auth Platform → Clients → Create client.** For *Application
   type* pick **TVs and Limited Input devices**, name it `Clip`, then choose
   Create. **The client secret is shown only this once** (Google's rule since
   2025), so set it on the droplet before closing that screen. If it's
   lost, add a new secret to the same client.
3. Put the two values on the droplet, one at a time:

```
cd /root/ecosystem && python3 scripts/set-credential.py clip YOUTUBE_CLIENT_ID
```
```
cd /root/ecosystem && python3 scripts/set-credential.py clip YOUTUBE_CLIENT_SECRET
```

4. Sign in. The command prints a code; enter it at google.com/device on the
   iPad and pick your channel:

```
cd /root/ecosystem && python3 -m clipper youtube-login
```

Anything approved before you signed in is waiting. Send it with
`python3 -m clipper publish`.

**Private until audited.** YouTube keeps uploads from a new Google Cloud
project *private* until the project passes YouTube's API compliance audit,
whatever Clip asks for. The studio shows the privacy YouTube actually
applied. To make approved clips go out public, apply for the audit (the
"YouTube API Services - Audit and Quota Extension" form in Google's
YouTube API documentation). It takes weeks. Until it passes, a private
upload can't be switched to public.

## One video from a Dropbox link (Clip's house)

In the village, Clip's house -> **Add a video**: pick whose video it is, paste
the Dropbox link to the video FILE (Share -> Copy link; a folder link is
refused), the title, and optionally the hooks. **Write hooks from the title**
drafts them with one cheap model call (about a tenth of a cent, inside Clip's
own daily cap and the shared one) - check and edit them before queueing.

**Add to Clip's queue** only saves the link. The 15-minute pickup timer takes
one link a tick: downloads it (or, when the disk is too full, reads it from
Dropbox in place), then transcribes and cuts it in the same run. The clips
appear under Clips, waiting for approval. A link that fails shows why, with
**Try again**.

The hooks are the video's own: two videos from one source can each hunt for
what their titles promise. A video without hooks uses its source's list.

The same from the terminal:

    python3 -m clipper hooks "LeBron's 76ers Look Like ELITE... ON PAPER" --source NAME
    python3 -m clipper queue NAME "https://www.dropbox.com/scl/fi/..." --title "..." --hunt "Embiid: embiid, joel; LeBron: lebron"
    python3 -m clipper inbox
    python3 -m clipper hunt VIDEO_ID "Topic: term, term"     then: refind VIDEO_ID

A single file's link needs no Dropbox app or key - the link itself is the
permission to read it. (The folder pickup below does need one.)

## Dropbox folder pickup

Instead of sending a link for every clip: one shared Dropbox folder per
source, and every video put in it is ingested and rendered. Clip only reads
the folder; it changes and deletes nothing there.

1. **Create a Dropbox app** at dropbox.com/developers/apps → *Create app*
   → *Scoped access* → **App folder** → any unique name. On its
   **Permissions** tab, tick `files.metadata.read` and `sharing.read`, then
   *Submit*. On its **Settings** tab are the *App key* and *App secret*:

```
cd /root/ecosystem && python3 scripts/set-credential.py clip DROPBOX_APP_KEY
```
```
cd /root/ecosystem && python3 scripts/set-credential.py clip DROPBOX_APP_SECRET
```

2. **Make the folder** in your Dropbox, e.g. `Clip - Plaqueboymax`. In the
   Dropbox app, go to *Share → Copy link* (anyone with the link can view).
   Then:

```
cd /root/ecosystem && python3 -m clipper source rules plaqueboymax --dropbox-folder "PASTE-THE-LINK"
```

3. Test it by dropping one downloaded clip in the folder:

```
cd /root/ecosystem && clipper/.venv/bin/python -m clipper pickup --run
```

Each file is picked up once, even after `forget`. Upload new content under
the same name and it counts as a new file. Files in subfolders aren't
picked up, and neither is anything that isn't a video. The studio lists
what was picked up and anything that couldn't be.

## Commands

| Command | Does |
|---|---|
| `python -m clipper status` | Videos, stages, errors, and today's spend. |
| `python -m clipper clips` | Clips with score, timestamps, reasons and file. |
| `python -m clipper retry <video>` | Puts a failed video back at the stage that failed. |
| `python -m clipper forget <video>` | Removes a video and every clip made from it, such as a test run. It refuses if a clip was posted, unless you add `--including-posted`; the post stays online. |
| `python -m clipper source list` | Sources and their evidence. |
| `python -m clipper delete <clip>` | Deletes a clip: its video goes and it leaves the studio (the Delete button). Not a rejection - Clip learns nothing from it. A posted clip stays up where it was posted. |
| `python -m clipper storage` | Where Clip's disk space is going. |
| `python -m clipper cleanup [--sources] [--yes]` | Lists, then with `--yes` deletes, the videos of posted, rejected and deleted clips; `--sources` also the original videos with no clip left waiting. A posted or rejected clip's video is deleted on its own as it happens. |
| `python -m clipper pickup --run` | Ingests new videos from the sources' Dropbox folders and renders them. Its timer runs it. |

Finished clips are saved in `clipper/var/clips/<video>/`, as `01.mp4` (best
first) plus `01.json` (everything about it). Viewing them on the iPad comes
with the Deck page in Phase 3. Until then, download them with your terminal
app's SFTP.

## Framing: each shot on its people

A short is upright and the footage is wide, so a clip shows about a third of
each frame. Which third is decided shot by shot (`clipper/framing.py`):
Clip finds the camera cuts and the faces in each shot, then

* **crop**: one person, or people sitting close: the strip, centred on them.
* **split**: two people too far apart for one strip (Gil's Arena's couch):
  one on the top half, one on the bottom, each zoomed to their face.
* **full**: three or more spread out, or nobody found: the whole frame across
  the middle on a blurred copy of itself, so nobody is cut out.

`clipper clips` shows each clip's shots on its `frame:` line. It needs
OpenCV in Clip's venv, once (free, about 100 MB; the face model is in the
repo):

```
cd /root/ecosystem && clipper/.venv/bin/pip install -r clipper/requirements.txt
```

Without it, clips are centre-cropped as before and the `frame:` line says so.

A clip framed on the wrong thing - a poster, an empty chair - says why with
`clipper framing CLIP`: every shot, every face in it (where, how big, how
often seen, how much it changed), and which were kept. A printed face is
dropped when it barely changes beside one that clearly does; on footage the
camera is slowly zooming, a picture can change as much as a person, and this
is where that shows:

```
cd /root/ecosystem && clipper/.venv/bin/python -m clipper framing 12
```
`"crop_mode": "center"` or `"blur"` in `clipper/var/config.json` goes back to
one layout for every shot.

Settings are changed in `clipper/var/config.json`. Only the keys you change
are needed, for example `{"max_clips_per_video": 3, "crop_mode": "blur"}`.
The full list is in `clipper/config.py`, and a misspelt key is refused
rather than ignored.

## Tests

```
python3 -m unittest tests.test_clipper -v
```

They need no Python packages. The speech model is replaced by real
faster-whisper output captured from the LibriVox reading. The end-to-end
test needs ffmpeg.
