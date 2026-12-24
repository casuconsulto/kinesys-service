# kinesys service — history / design notes

notes relocated from the readme in the 2026-12-24 documentation
sweep. current behavior lives in the readme and the code.

## shape decision (2026-12-07)

**fastapi behind caddy tls on api.casuconsulto.click:8001**, uvicorn
on internal 127.0.0.1:8002, systemd `kinesys.service` on the aws box.

- **vercel api routes proxying to ec2** — rejected. uploads through
  vercel serverless hit body-size limits and function timeouts, and a
  render takes minutes. (vercel prod was retired estate-wide
  2026-12-18; the playground is served through the deploy driver.)
- **a subdomain / caddy route** — done 2026-12-07.
  `api.casuconsulto.click` already pointed at the box and caddy
  already held a valid cert for it, so the route was just a new caddy
  block (`https://api.casuconsulto.click:8001` -> 127.0.0.1:8002)
  with the service moved to the internal port first. the gigglebitch
  api (`api.casuconsulto.click` -> :8000 on 443) was untouched and
  verified still healthy after the reload.
- **ec2-direct on its own port** — the gigglebitch api already runs
  this way (:8000, http). same pattern, isolated port, nothing shared.

## slices

- slice 1 (2026-12-07): one user, one track, end to end — upload,
  transcribe, align, stage. no login, no community features.
- manual render (2026-12-08, 0.9.0): uploading prepares the job;
  nothing renders until the playground's render button calls
  `POST /jobs/{id}/render`.
- 0.9.8: job assets (video section backgrounds), parameterized stage
  size, background layer.

## box notes (ec2, not in this repo)

- **needrestart pin (2026-12-08):** `kinesys.service` is blacklisted
  from auto-restart in `/etc/needrestart/needrestart.conf`
  (`qr(^kinesys) => 0` in `$nrconf{override_rc}`, backup at
  `needrestart.conf.bak-2026-12-08`). why: unattended-upgrades at
  06:11 utc dec 8 restarted the service mid-render and killed a job
  38.8s in. with the pin, library upgrades no longer restart kinesys
  — it restarts on the next deploy instead. if the box is ever
  rebuilt, re-apply this pin.
