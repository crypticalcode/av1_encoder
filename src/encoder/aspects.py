import functools
import logging
import subprocess
import sys
import time
from typing import Any, Callable, TypeVar, cast

from .logging_utils import compact_text, get_logger

# Define a generic type for functions so Mypy knows the decorator preserves signatures
F = TypeVar("F", bound=Callable[..., Any])
logger = get_logger(__name__)


class EncoderError(RuntimeError):
    """Base exception for failures that should stop the encode immediately."""


class CommandExecutionError(EncoderError):
    def __init__(
        self,
        cmd: list[str],
        returncode: int,
        stdout: bytes | str | None = None,
        stderr: bytes | str | None = None,
    ) -> None:
        self.cmd = cmd
        self.returncode = returncode
        self.stdout = _decode_output(stdout)
        self.stderr = _decode_output(stderr)
        super().__init__(self.summary())

    def summary(self) -> str:
        details = _diagnostic_output(self.stderr or self.stdout)
        return f"cmd_failed rc={self.returncode} exe={_cmd_exe(self.cmd)} detail={compact_text(details)}"


def _decode_output(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="ignore").strip()
    return value.strip()


def _diagnostic_output(output: str) -> str:
    if not output:
        return "no command output"

    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return "no command output"

    marker_words = (
        "error",
        "fatal",
        "failed",
        "panic",
        "exception",
        "warning",
        "denied",
        "invalid",
        "cannot",
        "unable",
    )
    marked = [line for line in lines if any(word in line.lower() for word in marker_words)]
    if marked:
        return " | ".join(marked[-6:])

    return " | ".join(lines[-8:])


def _cmd_exe(cmd: list[str]) -> str:
    return str(cmd[0]) if cmd else "<empty>"


def _cmd_value(cmd: list[str], flag: str) -> str | None:
    try:
        index = cmd.index(flag)
    except ValueError:
        return None

    next_index = index + 1
    if next_index >= len(cmd):
        return None
    return str(cmd[next_index])


def summarize_command(cmd: list[str]) -> str:
    parts = [f"exe={_cmd_exe(cmd)}"]
    input_path = _cmd_value(cmd, "-i")
    output_path = _cmd_value(cmd, "-o")
    if input_path:
        parts.append(f"in={input_path}")
    if output_path:
        parts.append(f"out={output_path}")
    return " ".join(parts)


def _ensure_fatal_logging_configured() -> None:
    root_logger = logging.getLogger("av1_encoder")
    if root_logger.handlers:
        return

    root_logger.setLevel(logging.INFO)
    root_logger.propagate = False
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname).1s %(message)s"))
    root_logger.addHandler(handler)


def _called_process_detail(error: subprocess.CalledProcessError) -> str:
    output = error.stderr or error.stdout or "no command output"
    if isinstance(output, bytes):
        output = output.decode("utf-8", errors="ignore")
    exe = _cmd_exe([str(part) for part in error.cmd]) if isinstance(error.cmd, (list, tuple)) else str(error.cmd)
    return f"cmd_failed rc={error.returncode} exe={exe} detail={compact_text(_diagnostic_output(output))}"

def task_logger(func: F) -> F:
    """Aspect: Standardized logging for high-level tasks."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        task_name = func.__name__
        logger.info("task=%s status=start", task_name)
        start_time = time.time()
        
        result = func(*args, **kwargs)
        
        duration = time.time() - start_time
        logger.info("task=%s status=ok dur=%.2fs", task_name, duration)
        return result
    return cast(F, wrapper)

def command_logger(func: F) -> F:
    """Aspect: Automatically logs shell commands."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        cmd: list[str] | None = None
        if args and isinstance(args[0], list):
            cmd = args[0]
            logger.info("cmd=start %s", summarize_command(cmd))
            logger.debug("cmd argv=%s", compact_text(" ".join(str(x) for x in cmd), limit=4000))
        
        start_time = time.time()
        result = func(*args, **kwargs)
        duration = time.time() - start_time

        if cmd is not None:
            logger.info("cmd=ok exe=%s dur=%.2fs", _cmd_exe(cmd), duration)
        return result
    return cast(F, wrapper)

def exception_handler(func: F) -> F:
    """Aspect: Centralizes error reporting."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except KeyboardInterrupt:
            _ensure_fatal_logging_configured()
            logger.error("fatal stage=%s type=KeyboardInterrupt detail=interrupted", func.__name__)
            sys.exit(130)
        except CommandExecutionError as e:
            _ensure_fatal_logging_configured()
            logger.error("fatal stage=%s %s", func.__name__, e.summary())
            logger.debug("traceback", exc_info=True)
            sys.exit(1)
        except subprocess.CalledProcessError as e:
            _ensure_fatal_logging_configured()
            logger.error("fatal stage=%s %s", func.__name__, _called_process_detail(e))
            logger.debug("traceback", exc_info=True)
            sys.exit(1)
        except Exception as e:
            _ensure_fatal_logging_configured()
            logger.error("fatal stage=%s type=%s detail=%s", func.__name__, type(e).__name__, compact_text(e))
            logger.debug("traceback", exc_info=True)
            sys.exit(1)
    return cast(F, wrapper)
