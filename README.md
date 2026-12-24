# kinesys service — upload a track, get a lyric video back

the backend for kinesys, oz's kinetic-typography lyric-video tool:
upload a song (and ideally its lyrics), and the service transcribes
it, aligns the lyric lines to the audio word by word, stages a
render plan, and — when told to render — produces an mp4 with the
words animated on screen. the editing surface is the playground at
https://kinesys.casuconsulto.click/; this service is its api and
render box.

live: https://api.casuconsulto.click:8001/ (`GET /health` answers
`{"ok": true, ...}`). history and shape decisions:
[docs/history.md](docs/history.md).

**there is no login and no auth.** anyone who can reach the url can
submit jobs, list jobs, and read their outputs. treat every job as
public; do not upload anything private.

## how a job flows

uploading prepares the job; nothing renders until a render request
arrives. jobs run one at a time on the box (a small ec2 instance —
amazon's rented server — with about 1gb of ram); the rest wait in a
fifo queue.

1. **transcribe** — word timings from the audio. when a Groq api key
   is configured on the box, transcription goes to Groq (a hosted
   speech-to-text api); otherwise it runs locally with faster-whisper
   (the `small` model, cpu). timings are cached by audio hash, so the
   same audio is never transcribed twice. the transcript's words are
   never trusted as lyrics — only its timings are used.
2. **align** — the uploaded lyric sheet is parsed into sung lines
   (blank lines skipped, `[tags]` are section markers, `[voice 1]` /
   `[voice 2]` split the two voices) and matched against the word
   timings. with no lyric sheet, the transcription itself becomes the
   lines, marked `auto_transcribed` and unreliable. a separate
   subscriber process can refine cached timings with WhisperX (a
   forced-alignment model) over the event stream below.
3. **stage** — if a `.play` / `.strat` file was uploaded, it is
   compiled to a render plan. these are kinesys's own little
   languages: a playbook (`.play`) says what each section of the song
   looks like, a strategy (`.strat`) is a reusable animation recipe.
   the job then rests in `ready_to_render`.
4. **render** — `POST /jobs/{id}/render`, optionally carrying the
   playground's current playbook and strategies, renders frames and
   muxes them with the audio: h264 crf 20, aac 192k. default stage is
   1024×1024 at 24fps; a playbook's `output` line or the render
   request can override width/height/fps for that render. a section
   can carry a `background`: video footage (a job asset, named by
   bare filename) or a generative animation under the type.

a service restart marks interrupted jobs failed rather than leaving
them stuck; `ready_to_render` jobs rest through a restart and can
still be rendered. failed jobs are resubmitted, not retried.

## endpoints

| method | path | what |
|---|---|---|
| GET | `/` | upload page (drag-and-drop + picker) |
| GET | `/health` | `{"ok": true, "service", "version", "queue"}` |
| POST | `/jobs` | multipart: `audio` (required), `lyrics`, `play`, `strat`, `title`, `assets` (video files for section backgrounds) -> 202 `{"job_id", "status": "queued"}`. an invalid `.play`/`.strat` is rejected with 400 before any job is created |
| GET | `/jobs` | list of jobs |
| GET | `/jobs/{id}` | status (stage, counts, plan, error) |
| POST | `/jobs/{id}/assets` | add video footage to an existing job (409 while rendering) |
| GET | `/jobs/{id}/assets` | the job's assets (name, bytes) |
| POST | `/jobs/{id}/render` | `{playbook_dsl?, strategies?, width?, height?, fps?}` -> 202; job must be `ready_to_render` (or `done`, to re-render) |
| GET | `/jobs/{id}/song` | playground payload: lines with per-word timings |
| GET | `/jobs/{id}/audio` | the uploaded audio |
| GET | `/jobs/{id}/video` | finished mp4 (409 until done) |
| GET | `/jobs/{id}/timings` | word timings json |
| GET | `/jobs/{id}/alignment` | line alignment json |
| GET | `/jobs/{id}/plan` | staging plan json |
| GET | `/jobs/{id}/log` | job log so far, plain text |
| GET | `/jobs/{id}/log/stream` | job log as a live event stream (sse) |
| POST | `/dsl/validate` | `{dsl, ...}` -> always 200 `{valid, layers, errors, warnings, normalized}` |
| GET | `/prims` | the 10 layer-0 animation primitives (position, scale, …) with defaults and syntax — the editor's autocomplete source |
| GET | `/strategies` | the system strategy library, compiled live from `pipeline/dsl/system/*.strat` |
| POST | `/builder/chat` | one conversational-builder turn: describe a look, get a validated playbook draft back. draft-only — never renders or submits a job |
| GET | `/events` | transcription-cache event stream (sse, replayable by last-event-id); the align subscriber listens here |
| GET/POST | `/cache/...` | read/write the transcription cache by audio+prompt hash; the align subscriber's return path |

cors is scoped to the playground origin for its reads and its two
writes (upload, render) plus builder chat. that is a browser
convenience, not access control — see the no-auth note above.

## layout

```
server.py            fastapi app (routes only)
worker.py            job queue + pipeline orchestration
pipeline/
  transcribe_upload.py / groq_transcribe.py   transcription
  align_upload.py / align_subscriber.py       lyric alignment
  transcription_cache.py                      hash-keyed timing cache
  render_plan.py / render_service.py          frame renderers
  background.py                               section backgrounds
  kinetic.py                                  layer-0 renderer
  builder.py                                  conversational builder
  declaration.json + _bacchus_tables.py       generated prim/easing tables
  dsl/                                        playbook/strategy language
                                              (vendored, see below)
static/index.html    upload page
kinesys.service      systemd unit (uvicorn on 127.0.0.1:8002,
                     behind caddy tls on :8001)
kinesys-align-subscriber.service   align subscriber unit (vm side)
deploy.sh            rsync + remote setup + smoke test
data/                job dirs + cache db (gitignored, lives on the box)
```

## vendored dsl copy

`pipeline/dsl/` is a vendored copy of the canonical kinesys dsl at
`~/workspace/suno/lyric-video/dsl/`. that tree is not a git repo, so
this repo's copy plus the hash manifest `pipeline/dsl-vendored.sha256`
are the versioned record. never hand-edit `pipeline/dsl/`: edit
canonical, then sync — copy and manifest are rewritten as one
deliberate act and committed together:

```bash
node scripts/sync-dsl.mjs           # canonical -> pipeline/dsl/ + manifest
node scripts/sync-dsl.mjs --check   # verify only; exit 1 on divergence
```

`pipeline/test_vendored_dsl.py` asserts vendored-vs-manifest in the
test suite (and canonical-vs-manifest when canonical is present), so
drift fails tests instead of being a memory. excluded from
copy/manifest: `__pycache__/`, `*.pyc`, and `vscode/` (the editor
extension lives only in canonical). canonical path override:
`KINESYS_DSL_CANONICAL=/path/to/dsl`. the dsl spec itself is
`pipeline/dsl/dsl-spec-2026-12-04.md`, with examples beside it.

## run / deploy

locally, with python 3 and the dependencies `deploy.sh` installs
(fastapi, uvicorn, python-multipart, faster-whisper, numpy, pillow,
httpx) plus ffmpeg on path:

```bash
uvicorn server:app --host 127.0.0.1 --port 8002
python3 -m unittest discover -s pipeline -p 'test_*.py'
```

deploy to the box:

```bash
./deploy.sh   # from the vm; needs the box ssh key + aws cli venv
              # (paths are at the top of the script)
```

the script rsyncs code, installs deps, creates the 2gb swapfile the
local whisper model needs, warms the model, installs/restarts the
systemd unit, opens port 8001 in the security group, and smoke-tests
`/health`. it does not touch caddy, dns, or the playground site. the
Groq key, when used, lives in an env file on the box only — never in
this repo; without it the service transcribes locally.

## limits

- one job at a time; a 4.5-minute track takes roughly 10–20 minutes
  of wall clock end to end on the box, split across prepare and
  render.
- audio cap 100mb; mp3/wav/m4a/flac/ogg/aac/opus. video assets cap
  500mb each, 10 per job.
- lyrics optional, but a job without them renders the
  auto-transcription, which is unreliable.
- no auth, no per-user anything (see the top).
