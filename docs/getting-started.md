# Getting started

A complete, beginner-friendly walkthrough: from a fresh computer to your first finished
AV1 video. You do **not** need any prior experience with command lines or video encoding.

---

## 1. Install Python

The app runs on Python 3.9 or newer.

- **Windows:** install from the Microsoft Store (search "Python"), or run
  `winget install Python.Python.3.12`. During a manual install, tick
  **"Add Python to PATH"**.
- **macOS:** `brew install python` (install [Homebrew](https://brew.sh) first if needed).
- **Linux:** `sudo apt install python3 python3-pip` (or your distro's equivalent).

To check it worked, open a terminal and run `python --version` (or `python3 --version`).

## 2. Download and start the app

1. Download this project and unzip it to a folder you can find again.
2. Start it:
   - **Windows:** double-click `start.bat`
   - **macOS:** double-click `start.command` (if macOS blocks it, right-click → Open the
     first time)
   - **Linux:** run `./start.sh` from a terminal
3. The first run installs the app's Python dependencies and then opens your browser at
   `http://127.0.0.1:8000`. Leave the little terminal window open while you use the app —
   closing it stops the server.

## 3. Install the encoding tools

Open the **Setup check** page (the app sends you there automatically if anything's
missing). Each tool shows as **ok** (green) or **missing** (red) with the exact command
to install it. Install everything red, then press **Re-check**. Repeat until all green.

| Tool | What it's for | Windows | macOS | Linux |
|------|---------------|---------|-------|-------|
| **FFmpeg** (+ ffprobe) | reads/writes video | `winget install Gyan.FFmpeg` | `brew install ffmpeg` | `sudo apt install ffmpeg` |
| **Av1an** | splits & drives the encode | `scoop install av1an` | `brew install av1an` | `cargo install av1an` |
| **SVT-AV1** (`SvtAv1EncApp`) | the AV1 encoder itself | release `.exe` on PATH | `brew install svt-av1` | `sudo apt install svt-av1` |
| **VapourSynth** (+ a source plugin: BestSource / FFMS2 / L-SMASH) | frame-accurate filtering | [official installer](https://www.vapoursynth.com/doc/installation.html) | `brew install vapoursynth` | `sudo apt install vapoursynth` |

> **Tip:** after installing a tool, close and reopen the app (or the terminal) so it picks
> up the change, then **Re-check**. On Windows, "on PATH" means the program's folder is
> listed in your system PATH environment variable — most installers do this for you.

You can also run `av1-doctor` in a terminal to get the same checklist as text.

## 4. Make your first encode

See [`first-encode.md`](first-encode.md).

## Something not working?

See [`troubleshooting.md`](troubleshooting.md).
