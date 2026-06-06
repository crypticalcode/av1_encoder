#!/usr/bin/env bash
# macOS: double-click this file in Finder to start the AV1 Encoder web app.
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m webui.launcher "$@"
