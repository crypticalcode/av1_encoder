#!/usr/bin/env bash
# Double-click or run this to start the AV1 Encoder web app.
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m webui.launcher "$@"
