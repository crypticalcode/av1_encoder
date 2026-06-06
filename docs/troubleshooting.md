# Troubleshooting

## The Setup check shows red rows

Each red row names a missing tool and the command to install it. Install it, then close and
reopen the app so it sees the change, and press **Re-check**. Run `av1-doctor` in a terminal
for the same checklist if the web page won't load.

- **"Python package … missing"** — run `pip install -e ".[web]"` from the project folder
  (the start script normally does this for you).
- **"Tool: ffmpeg / av1an / SvtAv1EncApp / vspipe — not found on PATH"** — the program isn't
  installed, or its folder isn't on your PATH. Reinstall it, or add its folder to PATH, then
  reopen the app.
- **"Encoder resource: defaults.toml / template.vpy"** — your copy of the app is incomplete.
  Re-download it, or run `av1-doctor --init`.

## The browser didn't open

Open it yourself and go to `http://127.0.0.1:8000`. If the port is busy, set a different one
before starting: `AV1WEB_PORT=8001` (Windows: `set AV1WEB_PORT=8001`).

## A job is stuck on "encoding"

This is almost always normal. Scenes are encoded in chunks and the progress bar only advances
when a whole scene finishes — a long or complex scene can take many minutes. The live log keeps
updating. (Chunk-level progress within a scene isn't shown yet.)

## A job failed

Open the job page; the red message explains why. Common causes:

- a tool went missing or crashed — re-check **Setup**,
- the input file moved or is unreadable,
- not enough disk space for temporary files.

You can fix the cause and **Re-run** the job.

## Where are my files?

Each job writes to its own folder under the app's data directory (`webui_data/jobs/<id>/out/`
by default). The **Outputs** page links straight to them. Change the location by setting
`AV1WEB_DATA` before starting.

## Configuration knobs (advanced)

| Variable | Default | Purpose |
|----------|---------|---------|
| `AV1WEB_DATA` | `./webui_data` | where the queue DB and job files live |
| `AV1WEB_PORT` | `8000` | web server port |
| `AV1WEB_HOST` | `127.0.0.1` | bind address (use `0.0.0.0` for LAN access) |
| `AV1WEB_BROWSE_ROOT` | your home folder | the top folder the file picker can browse |
