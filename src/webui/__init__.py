"""Local-first web UI for the AV1 encoder.

A FastAPI + HTMX + SSE front end and a separate worker process that drives the
existing ``av1-encode`` CLI as a subprocess. The encoder package is untouched;
progress is derived from the encoder's own ``key=value`` logs.
"""

__all__ = ["__version__"]

__version__ = "0.1.0"
