# kinesys-service

upload a song, get back a kinetic-typography lyric video: the words
arriving one at a time, timed to the singing. this repo is the
backend service behind kinesys (the web frontend/playground lives in
the sibling `kinesys` repo). the live instance runs at
`https://api.casuconsulto.click:8001/`.

uploading only *prepares* a job — transcribe, align the lyric sheet
to the audio, stage a render plan. nothing renders until someone
explicitly asks (`POST /jobs/{id}/render`), so a job can sit staged
while its staging is tweaked in the playground.

there is currently no login and no per-user separation: anyone who
can reach the service can submit and list jobs. treat it as a
single-user/personal deployment, not a public product.

## how it works

a FastAPI app (`server.py`, routes only) with a background worker
(`worker.py`) running jobs one at a time from a FIFO queue — the
production server is small, and transcription is memory-hungry.
each job goes through four stages:

1. **transcribe** — ffmpeg decodes the audio to 16kHz mono wav;
   faster-whisper (small model, int8, cpu) produces word timings.
   if a `GROQ_API_KEY` is configured, groq's hosted whisper is tried
   first, with local transcription as fallback. whisper is used as
   a clock, not a witness: its words are never trusted over the
   uploaded lyric sheet.
2. **align** — the uploaded lyrics are parsed into sung lines
   (blank lines skipped, `[tags]` are section markers,
   `[voice 1]`/`[voice 2]` split two voices) and matched against
   the transcription timings. with no lyric sheet, lines are built
   from the transcription itself and marked `auto_transcribed`
   (unreliable).
3. **stage** — an optional `.play`/`.strat` file (this project's
   staging dsl: playbooks and strategies describing how words move)
   is compiled to a render plan. the job then rests in
   `ready_to_render`.
4. **render** — on request, frames are drawn word by word
   (center-stack fly-in + scale) and piped to ffmpeg: 1024×1024
   mp4, h264, aac audio. a render request may carry a fresh
   playbook/strategies from the playground, or render the staged
   plan as-is.

a service restart marks interrupted jobs failed (resubmit them),
except `ready_to_render` jobs, which survive and can still render.

## endpoints

| method | path | what |
|---|---|---|
| GET | `/` | upload page (drag-and-drop + picker) |
| GET | `/health` | `{"ok": true, ...}` |
| POST | `/jobs` | multipart: `audio` (required, ≤100MB; mp3/wav/m4a/flac/ogg/aac/opus), `lyrics`, `play`, `strat`, `title` (optional) → 202 `{"job_id", "status": "queued"}` |
| POST | `/jobs/{id}/render` | `{playbook_dsl?, strategies?}` → 202; job must be `ready_to_render` (or `done`, to re-render) |
| GET | `/jobs` | list jobs |
| GET | `/jobs/{id}` | job status (stage, counts, plan, error) |
| GET | `/jobs/{id}/video` | finished mp4 (409 until done) |
| GET | `/jobs/{id}/timings` | word timings json |
| GET | `/jobs/{id}/alignment` | line alignment json |
| GET | `/jobs/{id}/plan` | staging plan json |
| GET | `/jobs/{id}/song`, `/jobs/{id}/audio` | song payload / source audio for the playground |
| GET | `/jobs/{id}/log`, `/jobs/{id}/log/stream` | job log (plain / streaming) |
| POST | `/dsl/validate` | validate staging-dsl text |
| GET | `/prims`, `/strategies` | dsl primitives / built-in strategies |
| POST | `/builder/chat` | chat endpoint that helps author staging |
| GET | `/events`, `/cache/...` | progress events and the transcription/alignment cache used by sibling tools |

## run it

prerequisites: python 3, ffmpeg, and fonts (`fonts-noto-core` on
debian/ubuntu). there is no requirements file; the dependency list
lives in `deploy.sh`:

```bash
python3 -m venv venv
venv/bin/pip install fastapi "uvicorn[standard]" python-multipart \
  faster-whisper numpy pillow httpx
venv/bin/uvicorn server:app --host 127.0.0.1 --port 8002
```

then open <http://127.0.0.1:8002/>. the first transcription
downloads the whisper small model (~470MB). jobs and cache live
under `data/` (override with `KINESYS_DATA_DIR`). expect minutes
per track on modest hardware — transcription plus a 24fps render
is the slow part, split across the prepare and render steps.

## configuration

host-specific values are environment variables (or keys in
`~/.config/kinesys/config.json`), each defaulting to the value the
live deployment uses, so a fresh clone runs unset:

- `KINESYS_PLAYGROUND_ORIGIN` — frontend origin allowed by cors
  (default `https://kinesys.casuconsulto.click`)
- `KINESYS_SERVICE_BASE` — public base url this service reports to
  clients (default `https://api.casuconsulto.click:8001`)
- `KINESYS_DATA_DIR` — job dirs + transcription cache
  (default `./data`)
- `GROQ_API_KEY` — optional; enables hosted transcription with
  local fallback. `GROQ_MODEL` defaults to `whisper-large-v3-turbo`.
- `HARNESS_URL` — optional inference endpoint for the builder chat
  (default `http://127.0.0.1:18085`)

## structure

- `server.py` — FastAPI app (routes only)
- `worker.py` — job queue + pipeline orchestration
- `pipeline/` — transcribe / align / stage / render steps, the
  staging dsl (`pipeline/dsl/`), groq transcription, cache, and
  the builder-chat logic
- `static/index.html` — the upload page
- `kinesys.service`, `kinesys-align-subscriber.service` — systemd
  units (uvicorn on `127.0.0.1:8002`, behind a Caddy tls proxy in
  production)
- `deploy.sh` — production bootstrap: rsync to the server, install
  dependencies, warm the model, install the systemd unit,
  smoke-test. it reads its target from `~/.config/kinesys/deploy.env`.

## status / limits

- one job at a time; a few-minute track takes on the order of
  10–20 minutes wall clock end to end on the production server
- no auth, no retries after restart (see above), no retention
  policy yet
- planned, not built: login + per-user jobs, rendering directly
  from the compiled v2 plan, faster renders

[docs/history.md](docs/history.md) holds the previous readme:
hosting-shape rationale, the full configuration table, and
operational notes.
