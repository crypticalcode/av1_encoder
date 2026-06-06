# AV1 Encoder

Turn your videos into small, high-quality **AV1** files — from a friendly web page,
no terminal or config files required.

It wraps the command-line encoder ([Av1an](https://github.com/master-of-zen/Av1an) +
SVT-AV1 + VapourSynth) with:

- a **web UI** to build the settings from a form and launch encodes,
- a **queue** that survives restarts, with live progress, cancel, and re-run,
- an **outputs page** to preview, play, and download the result.

## Quick start (3 steps)

1. **Download** this project and unzip it.
2. **Start it:**
   - **Windows** — double-click `start.bat`
   - **macOS** — double-click `start.command`
   - **Linux** — run `./start.sh`

   The first run installs what it needs and then opens your browser automatically.
3. **Finish setup.** The app opens a **Setup check** page listing the encoding tools
   (FFmpeg, Av1an, SVT-AV1, VapourSynth). Install anything marked *missing* using the
   command it shows, press **Re-check** until everything is green, then click
   **Create your first encode**.

That's it. New to this? Read [`docs/getting-started.md`](docs/getting-started.md), or open the
**Help** page inside the app.

## For developers

```bash
pip install -e ".[web,dev]"     # install with web + test extras
av1-doctor                      # check the toolchain from the terminal
av1-start                       # launch web + worker + browser
# or run the pieces separately:
av1-web                         # FastAPI server (uvicorn)
av1-worker                      # job queue worker
pytest -q                       # tests
```

The web UI lives in `src/webui/` and runs the existing `av1-encode` CLI
(`src/encoder/`) as a subprocess, deriving progress from its logs. See
[`docs/`](docs/) for the full guides.
