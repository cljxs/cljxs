# Routing table - where things live

Read this before searching. Find the row for the request, open only the files
it names, and **grep for the anchor** (a function or constant name) instead of
reading a big file whole. Line numbers drift; anchors do not.

Big files - never read whole:
`mission-control-api/public/village.html` (~4,200 lines), `scripts/paul.py`
(~3,900), `tests/test_parsers.py` (220+ classes), `clipper/cli.py`.

`tests/test_routing.py` fails when a path here stops existing, or when a new
script, Deck module, page or unit is not listed - so update this file with
the change that needs it.

## Agents

| Agent | What it does | Runs by (timer, ET unless noted) | Code | Deck page / API | Tests |
|---|---|---|---|---|---|
| Ace | sports bets (NBA/NFL/college) | `ace-cycle` 11:30, 23:30; `ace-fetch` every 30 min; `ace-close` | `scripts/ace-cycle.sh`, `scripts/ace-fetch.py`, `scripts/ace-book.py` (money, `is_props`, `find_result`, `regrade`), `scripts/ace-clv.py` (`closing`), `scripts/ace-sharp.py`, `scripts/ace-judge.py`, `scripts/ace-focus.py`, `scripts/ace-baselines.py`, `scripts/ace-verify.py`, `scripts/ace-study.py` (read-only: where profit could come from), `scripts/ace-edge.py` (read-only: every bettor, every bet and the whole market, grouped - `decision`, `grouped`, `ideas`) | `/ace` `mission-control-api/ace.js`, `mission-control-api/public/ace.html` | `tests/test_ace_board.py`, `tests/test_ace_study.py`, `tests/test_ace_edge.py`; test_parsers `Ace*` |
| Ace Props | NBA player points milestones by plain code (no AI; the minutes model and a worth band), 2 bets a day, on Ace's bankroll but out of his measures | `ace-props` 12:30, 17:30; `ace-props-close` /10 min 12:00-23:50 | `scripts/ace-props.py` (`ladder_from`, `defense`, `judge`, `pick`, `grade`; the minutes model, which it bets on since 2026-12-03: `model_forecast` (usage: `shots_of`, `league_pps`, `fill_shots`), `judge_model`, `model_state_before` / `model_add_game`, `replay_model`) | `/ace-props` `mission-control-api/ace-props.js`, `mission-control-api/public/ace-props.html`; button on `/ace` | `tests/test_ace_props.py` |
| Line Shopper | Pinnacle's true odds (margin out five ways: equal margin, additive, Shin, odds ratio, log) vs the best price at nine US books; bets when worth +2% under every way and Pinnacle agrees with the US books' median (`crowd`), its own paper $10,000, graded by Pinnacle's close; second free Odds API key (`ODDS_API_KEY_NFL`) | `ace-shop` 10:30, 13:30, 16:30, 18:45; `ace-shop-close` /5 min 09:00-23:55 | `scripts/ace-shop.py` (`true_chances`, `worth`, `judge_game`, `pick`, `record_closes`, `clv_of`, `check`); games from ace-fetch's context files, `scripts/ace-sharp.py` `join`; money `scripts/ace-book.py` on its own files (agents/ace/state/shop/) | a tab on `/ace`: `/api/ace/no-ai` in `mission-control-api/ace.js`, `mission-control-api/public/ace.html` | `tests/test_ace_shop.py` |
| Peter | NFL/NBA player props, weather, defense vs position | `peter-defense` 06:40 | `scripts/props-forecast.py`, `scripts/nfl-defense.py` | `/peter` `mission-control-api/props.js`, `mission-control-api/public/peter.html` | `tests/test_defense.py`; test_parsers `Peter*`, `Props*` |
| Belfort | paper stock trader | `belfort-cycle` Mon-Fri 09:35, 12:00, 15:55; `belfort-fetch` /10 min; `belfort-exits` /10 min; `belfort-review` monthly | `scripts/belfort-cycle.sh`, `scripts/belfort-fetch.py`, `scripts/belfort-trade.py` (book, exits, `book_gap`, `spy_move`, `bear`, market check `regime` / `index_for` / `SPY_CLUSTERS`), `scripts/belfort-learn.py` (`pass_outcomes`), `scripts/belfort-verify.py`, `scripts/indicators.py`, `scripts/market-scan.py` | `/markets` `mission-control-api/belfort.js`, `mission-control-api/public/markets.html` | test_parsers `Belfort*` |
| Belfort Quick | short swings on Belfort's 79 stocks, plain code, its own $10,000: one buy a day at 15:30 ET by a 10-point score, stop -2.5% trailing 2.5%, +5% target, 10 trading days | `belfort-exits` every 10 min (its `tick`) | `scripts/belfort-quick.py` (`score`, `refusal`, `day_exit`, `tick`, `replay`) | Markets page Quick tab, `/api/belfort/quick` in `mission-control-api/belfort.js` | `tests/test_belfort_quick.py` |
| Bolt | crypto momentum trader, plain code (+ news book asks the plan; + Bolt Quick, small moves and a tight stop) | `bolt-cycle` every 10 min | `scripts/bolt.py` (`exit_reason`, `stop_for`, `trailing`, `take_profit`, `top_up`, `blocked`, `replay`, NEWS_*; Bolt Quick `QUICK_RULES`, `rules`, `tick_quick_book`, `quick_board`) | `/bolt` `mission-control-api/bolt.js`, `mission-control-api/public/bolt.html` | test_parsers `Bolt*` |
| Coach | three coaches, never mixed (Belfort, Bolt with both books, Ace): each its own journal, daily analysis and Sunday question under `coach/<name>/` (never changes rules; none for Ace until 2026-12-01) | `coach-daily` 00:20; `coach-weekly` Sun 20:10 | `scripts/coach.py` (`belfort_passes`, `market`) | `/coach` `mission-control-api/coach.js`, `mission-control-api/public/coach.html` | `tests/test_coach.py` |
| Scout | Etsy niche research, ideas for Emily | `scout-cycle` 08:00 CT; `scout-niches` 06:30 CT; `scout-ideas-now` (both, from the house's Find new ideas now button) | `scripts/scout-cycle.sh`, `scripts/niche-scan.py`, `scripts/scout-ideas.py`, `scripts/scout-review.py`, `scripts/trend-probe.py`, `scripts/ip-check.py`, `scripts/etsy-probe.py` | `mission-control-api/scout.js`; village `drawIdeas`, `loadScoutScan` | `tests/test_scout_scan.py`; test_parsers `Scout*` |
| Emily | designs -> Printify drafts (never publishes) | task queue (`scripts/task-dispatcher.py`); `redraw-art` hourly | `scripts/emily-new-build.py`, `scripts/emily-assets.py` (`generate`; free backup artist `cf_generate`, `cf_prompt`, `drawn`), `scripts/emily-finish.py` (`needs_art`, `stuck`, redraw, `compare` paid vs the build now), `scripts/emily-printify.py`, `scripts/emily-listing.py`, `scripts/emily-build.py`, `scripts/emily-verify.py`, `scripts/emily-banner.py`, `scripts/knockout.py`, `scripts/blanks.py`, `scripts/disclosures.py` | `/emily` `mission-control-api/emily.js`, `mission-control-api/public/emily.html` (gallery, Try again, Request revision, Kill) | test_parsers `Emily*`, `Printify`/`Sticker`/`Mug` classes, `WhiteArtPrintsBlankOnAWhiteSticker`; `tests/test_shop.py` `EmilysStudio` |
| Shop / TikTok kits | store board, Etsy report, daily TikTok kit (never posts) | `tiktok-kit` 09:48 | `scripts/store-board.py`, `scripts/store-report.py`, `scripts/tiktok-kit.py`, `scripts/scene.py` (places, people, paid scenes), `scripts/listing-video.py` (STYLES); cover looks `LOOKS` / `COVERS` in tiktok-kit.py, fonts `assets/fonts/` | `/shop` `mission-control-api/shop.js`, `mission-control-api/public/shop.html` | `tests/test_shop.py` |
| Paul | local-business websites + pitches (never contacts anyone) | `paul-cycle` 16:45 CT; Studio buttons | `scripts/paul-cycle.sh`, `scripts/paul.py`, `agents/paul/templates/` | `/paul` `mission-control-api/paul.js`, `mission-control-api/public/paul.html` | `tests/test_paul.py`; test_parsers `PaulHasAWorkshop` |
| Clip (+ Spotter) | permitted video -> captioned shorts; YouTube research | `clip-pickup` /15 min | `clipper/` (see below) | `mission-control-api/clip.js`; village `openClipPanel`, `drawClip`, `drawPost`, `editSubtitles` | `tests/test_clipper.py`; test_parsers `ClipHasAStudio` |
| Stan | software pains from Hacker News | `stan-fetch` 06:12 CT; `stan-cycle` 06:22 CT | `scripts/stan-fetch.py`, `scripts/stan.py` | `/stan` `mission-control-api/stan.js`, `mission-control-api/public/stan.html` | `tests/test_stan.py` |
| Warren | the owner's Before-You-Buy Checklist filled in for any US stock: code computes every number (SEC filings, Yahoo chart, Nasdaq forecasts); one Opus question on the plan (web search, `warren` in engines.json) writes the business, rivals, risks and sell rules, checked by `read_answer`; holdings list for Step 6 | Run the checklist button on his page; `warren-recheck` Mon-Fri 19:15 (re-runs saved stocks that filed a new 10-Q/10-K); `warren-news` every 2 h 07:20-21:20 (headlines on what you own - Belfort's, the rest with his fetcher, plus a Google News search for each stock's own rule words - judged by Sonnet against each stock's sell rules and buy-more test; alerts on What I own and the village badge); `warren-book` 07:40-21:40 ET every 2 h (the paper book: High/Major news -> Warren's check -> a Bull and a Risk manager on Sonnet and a Bear on OpenRouter's openai/gpt-5.4-mini (`SEAT_MODELS`, capped by limits.json `warren_book_daily_ai`), each seat its own evidence (`evidence`: `article_text`, `news_history`, `record_on`, `market_mood`, `insiders`, `short_interest`, `analysts`, `correlation`), three rounds (`STAGES`: vote, cross-examine with `read_question`, answer and vote), only a unanimous final vote trades, code sizes it - 10% a buy, 20% a stock, $500 paper cash on top of a copy of the holdings); `warren-book-ideas` Sun and Wed 18:40 ET (Opus searches for new stocks, Warren checks each, the panel meets); a meeting with no trade leaves a follow-up (`follow_up`, `due_followups`, `earnings_day`: what each member waits for, a day to meet again, sooner after earnings or a Warren re-check) | `scripts/warren.py` (`numbers`, `sec_ua`, `sources`, `position`, `prices`, `bought`, `sold`, `derive`, `FORMULAS`, `worked_math`, `plain_words`, `table_notes`, `table_means` / `table_blank` (Step 5's meanings, why a blank is blank), `vs_rivals` / `RIVAL_ROWS` (each step's rows beside the rivals), `stale_figures`, `second_source`, `cross_check`, `settle` (the filing says who is right), `filing_lines`, `settle_by_asking`, `read_settle_answer`, `alarms`, `filings`, `watch_news`, `holding_headlines`, `rule_terms`, `watch_terms`, `search_headlines`, `rule_hits`, `read_news_answer`, `IMPORTANCE`, `news_board`, `cmd_notes`, `ttm`, `debt_at`, `rate_cash`, `debt_purpose`, `cash_lines` / `CASH_LINES` / `where_cash_went` (Part B: the debt row's 12 months, every way cash went), `debt_story` (Opus names the bonds and deals, code brings the figures), `rate_price`, `decide`, `read_answer`, `RUNS_PER_DAY`, `sec_industry` (the SEC's industry code, kept a month)); `watch_news` takes `symbols` / `alerts_path` / `seen_path` so the book runs the same watcher; `scripts/warren-book.py` (the paper book: `seed`, `check_for`, `recap`, `ROLES`, `SEAT_MODELS`, `panel_question`, `read_vote`, `_new_figures` (no figure the panel was not given; a rounding of a given one counts as given), `meet`, `panel_ask`, `or_ask`, `act`, `size_buy`, `size_sell`, `problems`, `important_alerts`, `cooling` / `last_meeting` / `COOL_DOWN_DAYS` (High news waits 3 days after a meeting on the stock; Major news or a 10% move does not), `tick`, `ideas`, `read_ideas`, `board`, `unseen_trades`; for the tabs `prefetch`, `credit_dividends`, `target_of`, `cash_value`, `fair_values`, `chart` (refetched when saved without `divs`), `fetch` command (prices, dividends, targets, industry codes now; no AI, no trades), `snapshot` (each stock's value in `parts`; every run for 30 days, then the day's last), `cash_left_out` / `FINANCIAL_SIC` / `CASH_MAX_TIMES_PRICE` (no cash-flow value for banks and insurers, or over 3x the price or the top analyst target)); `scripts/warren-pages.py` (the book's Holdings, Analysis, Valuations, Dividends, Returns and Updates tabs, every figure: `header`, `holdings` (`snowflake_of`, `book_summary`, `growth_used`, `ANNUAL_AFTER_DAYS`), `rated_rows`, `day_change`, `daily`, `perf_lines`, `metric`, `CHARTS`, `scorecard`, `risk_block`, `correlation_block`, `valuations`, `dividends`, `returns`, `updates`, `CATEGORIES`, `mark`, `tab`) | `/warren` `mission-control-api/warren.js` (+ `/api/warren/book`), `mission-control-api/public/warren.html` (Paper book card, `drawBook`, `bookTabs`; `/warren#book` opens it as the Panel tab - meetings, trades, follow-ups, watchlist; `/warren#check=SYM` opens a saved check), `/warren-book` `mission-control-api/public/warren-book.html` (six tabs: `drawHoldings`, `sidebar`, `dest` / `webLink` (where an update opens), `flake`, `valueChart`, `pctChart`, `note`; `/api/warren/book/tab/:name`, `/api/warren/book/updates`); village NAV `warren`, house `themed('warren'` | `tests/test_warren.py`, `tests/test_warren_book.py`, `tests/test_warren_pages.py` |
| Agent Room (Sylvester) | idea -> reviewed build plan | `agentroom-runner` | `scripts/agentroom.py`, `scripts/agentroom-guard.py`, `scripts/agentroom-builder-setup.sh`, `agentroom/roles.json` | `/agentroom` `mission-control-api/agentroom.js`, `mission-control-api/public/agentroom.html` | `tests/test_agentroom.py`, `tests/test_agentroom_build.py`, `tests/test_app_ai.py`, `tests/test_site.py` |
| Fury (manager) | every agent reports to him; the owner's daily debrief (needs you, proposals to approve), safe fixes he makes himself (`SAFE_FIXES`). The GM is retired into him (2026-10-30). Sonnet on the plan (`fury` in engines.json) | `fury-cycle` 08:30 CT (collector); `gm-brief` 08:50 CT (his debrief) | `scripts/fury-collect.py`, `scripts/gm.py` (Fury's brain: `health_facts`, `check_attention`, `check_fixes`, `make_fixes`, `decide`) | `/fury` `mission-control-api/public/fury.html` (reads `/api/townhall`); village NAV `fury` | test_parsers `GMHarness`, `TheGM*`, `FuryIsTheManager` |
| Brain map | every agent and what passes between them: standing wires (each a code line a test finds) and the week's traffic | on demand (the page) | `scripts/brain.py` (`NODES`, `WIRES`, `runs`, `task_traffic`) | `/brain` `mission-control-api/brain.js`, `mission-control-api/public/brain.html`; village NAV `brain` | `tests/test_brain.py` |
| Town Hall | budget, Fury's debrief, knowledge | - | `scripts/knowledge.py`; `mission-control-api/townhall.js` | village `drawHall`, `drawGm`, `actOnProposal` | test_parsers `TheTownHall*` |

Each agent's rules: `agents/<name>/_<name>-agents-header.md` (AGENTS.md is
generated - edit the header, then `scripts/deploy.sh <name>`).

## One fact, one owner - import it, never restate it

| Question | Owner |
|---|---|
| What time / which wake slot is it (Eastern) | `scripts/et_time.py` |
| Which engine and model wakes an agent | `tasks/engines.json`, read only by `scripts/wake.py` (`wake.py ask` = one question, no tools) |
| One OpenRouter call and its cost | `scripts/or_chat.py` |
| Today's AI spend vs cap | `scripts/budget.py`; estimates `scripts/cost-estimate.py`; caps `tasks/limits.json` |
| Could an agent run / did it run | `scripts/preflight.py` / `scripts/health-check.py`; last wake `scripts/last-run.py` |
| Writing a memory line, the sign-off | `scripts/remember.py`, `scripts/signoff.py` |
| What each agent is told the owner accepted (shared lessons) | `scripts/knowledge.py` (`agent_brief`, `NOT_BRIEFED`); read by scout/belfort/paul cycles, `task.py wake_message`, `coach.py coach_lessons` |
| Task queue (create/complete) | `scripts/task.py`, `scripts/task-dispatcher.py`, `BACKBONE.md` |
| Credentials | `scripts/set-credential.py`, `scripts/check-credentials.py` (never print one) |
| What needs the owner on each Deck tab | `scripts/attention.py` -> `mission-control-api/attention.js` |
| Model slugs, model comparison | `scripts/set-agent-model.sh`, `scripts/model-trial.py` |
| A Claude plan login | `scripts/new-claude-login.py` |
| Provider error or agent error | `scripts/check-provider-error.py` |
| Which tests to run, how long they take | `scripts/run-tests.py` (`--changed`, `--list`); CI runs it too; `tests/test_run_tests.py` |
| Reddit, read through web search (Scout, Stan, Belfort; not Ace until 2026-12-01) | `scripts/reddit_search.py` (`find`, `read_items`, `once_a_day`); engine `reddit` in `tasks/engines.json` |

## The Command Deck (Express, port 3001)

* `mission-control-api/server.js` - requires each `<area>.js` and calls its
  `register(app)`; serves each page at `app.get('/<page>'`. A new page = a
  module + a `public/<page>.html` + a route + village `FRAMES` and `NAV`.
* `mission-control-api/dashboard-data.js` - the dashboard's agent rows;
  `mission-control-api/db.js` - ROOT, the tasks DB; `mission-control-api/reports.js` - reports.
* Restart: `python3 scripts/restart-deck.py` (waits for jobs). Start script
  `scripts/mission-control-start.sh`. A changed Deck module needs a restart; a
  changed page under `mission-control-api/public/` does not.
* Village anchors in `mission-control-api/public/village.html`: `const NAV`, `const FRAMES`, `openFrame`,
  `renderFrame`, `avatarSrc` (character pictures), feed `last_run_utc`,
  `openPanel`, Scout `drawIdeas`, Clip
  `openClipPanel`/`drawClip`/`drawPost`/`clipCard`/`editSubtitles`/`fixSubtitles`/`changeLength`,
  Town Hall `drawHall`. Shared front-end helpers: `mission-control-api/public/shared/` -
  `mission-control-api/public/shared/busy.js` is the loading sign every page loads (a
  button's `data-busy` names a slow job).

## Clipper (`clipper/`, its own `clipper/DESIGN.md`)

| Stage / feature | Module |
|---|---|
| CLI commands (`python -m clipper ...`) | `clipper/cli.py` (grep `def cmd_<name>`) |
| Settings and paths | `clipper/config.py` (`DEFAULTS`) |
| DB schema + migrations | `clipper/db.py` |
| Rights gate, sources | `clipper/rights.py` |
| Ingest, Dropbox pickup, link inbox, comments/pins | `clipper/ingest.py`, `clipper/dropbox.py`, `clipper/inbox.py` |
| Transcribe, spellings; sentences Whisper dropped (`holes`, `relisten`, `fill`) | `clipper/transcribe.py` |
| Moments, scoring, campaign lists | `clipper/moments.py`, `clipper/score.py`, `clipper/campaign.py` |
| Complete thoughts: where each story/argument starts and ends (Sonnet on the plan) | `clipper/stories.py` (`read`, `apply`, `cuts_into`) |
| Stages, recut, subtitles (`set_subtitles`, `recut`, `clip_ass`), change length (`retime`) | `clipper/pipeline.py` |
| Framing on faces (`shot_layout`, `crowd`) | `clipper/framing.py` |
| ffmpeg render, clean copy, `burn`, watermark | `clipper/render.py`, `clipper/media.py`, `clipper/cutout.py` |
| Captions (ASS) | `clipper/captions.py` |
| Title/caption/hashtags | `clipper/postcopy.py` |
| Approve, reject, delete, post; YouTube upload | `clipper/publish.py` (`delete`), `clipper/youtube.py` |
| Spotter (YouTube research, quota) | `clipper/trends.py` |
| Trimming a short clip to its moment | `clipper/trim.py` |
| What the Deck shows | `clipper/report.py` (`snapshot`) |
| Update video's progress bar (ffmpeg `-progress`, `clipper progress`) | `clipper/progress.py` |
| Disk space: finished clips' videos deleted, `cleanup`, `report` | `clipper/storage.py` (`drop_clip_files`, `finished_sources`) |

## paul.py anchors

`cmd_brief` (FACTS block), `cycle_plan`, `run_checks` / `check_site` /
`reference_problems` (what check refuses), `cmd_finish` (deploy, records),
`prospect_problems`, `find_leads` / `SEARCHES` / `towns` (finder),
`cmd_places` / `google_check`, `add_photo` / `place_supplied`, `cmd_approve`
/ `cmd_build` / `clean_ref`, `cmd_deck` (Studio JSON), `REFERENCES`, `PROBLEMS`.

## Tests - which file

Run them with `scripts/run-tests.py` - four classes at a time, in a frozen copy
of the tree so an edit mid-run cannot fail it:

* `python3 scripts/run-tests.py --changed` - before a push: the test files tied
  to what changed (a backticked path in the same row of a table here, or a test
  that names the file), plus test_parsers and test_routing. `--list` says why
  each was picked. A changed file nothing ties to runs everything.
* `python3 scripts/run-tests.py` - everything; `... test_clipper.Posting` - one class.

It prints its own time. Each class's last time is kept in tests/.timings.json
(untracked) - that, not a number in this file, is how long the suite takes.

| Area | File |
|---|---|
| Parsers, cross-cutting rules, Deck wiring, most agents | `tests/test_parsers.py` (grep a class name) |
| Shop, TikTok kits, scenes, store board | `tests/test_shop.py` |
| Paul | `tests/test_paul.py` |
| Clip | `tests/test_clipper.py` |
| Coach | `tests/test_coach.py` |
| Peter defense | `tests/test_defense.py` |
| Ace board | `tests/test_ace_board.py` |
| Ace Props | `tests/test_ace_props.py` |
| Line Shopper | `tests/test_ace_shop.py` |
| Ace study (read-only report) | `tests/test_ace_study.py` |
| Ace edge (read-only report) | `tests/test_ace_edge.py` |
| Belfort Quick | `tests/test_belfort_quick.py` |
| Scout scan | `tests/test_scout_scan.py` |
| Stan | `tests/test_stan.py` |
| Warren | `tests/test_warren.py` |
| Warren's paper book | `tests/test_warren_book.py` |
| Warren's paper book tabs | `tests/test_warren_pages.py` |
| Reddit through web search | `tests/test_reddit_search.py` |
| Brain map | `tests/test_brain.py` |
| Agent Room | `tests/test_agentroom.py`, `tests/test_agentroom_build.py`, `tests/test_app_ai.py`, `tests/test_site.py` |
| Engines, wake | `tests/test_wake.py`, `tests/test_models.py`, `tests/test_new_claude_login.py` |
| Deck restarts (`scripts/restart-deck.py`), attention (`scripts/attention.py`, Warren's news badge), village frames (`mission-control-api/public/village.html`) | `tests/test_restarts.py`, `tests/test_attention.py`, `tests/test_village_frame.py` |
| This table (`ROUTING.md`) | `tests/test_routing.py` |
| The test runner | `tests/test_run_tests.py` |

Real captured inputs live in `tests/fixtures/`; refresh with
`scripts/capture-fixtures.py`. Before any push: `scripts/check-secrets.py`.

## Deploy and the droplet

* Units: `deploy/<name>.service` + `.timer`, installed by `scripts/deploy.sh`
  (also rebuilds AGENTS.md via `scripts/merge-header.sh`). Agent tools:
  `scripts/set-agent-tools.sh`. Network: `scripts/tailscale-setup.sh`.
* Root on the droplet: `/root/ecosystem`. Pulling code is enough for
  scripts and `clipper/`; a changed header needs `scripts/deploy.sh <name>`;
  a changed Deck `.js` needs `python3 scripts/restart-deck.py`.
* Other docs: `BACKBONE.md` (queue/API), `clipper/DESIGN.md`,
  `agentroom/README.md`, `HANDOFF-AGENT-ROOM.md`, `HANDOFF-ACE-BELFORT-BOLT.md`, `HANDOFF-PAUL.md`, `HANDOFF-SCOUT-EMILY.md`, `HANDOFF-CLIP.md`, `docs/` (public site pages).
