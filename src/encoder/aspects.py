import functools
import subprocess
import sys
import time
from typing import Any, Callable, TypeVar, cast

from .logging_utils import get_logger

# Define a generic type for functions so Mypy knows the decorator preserves signatures
F = TypeVar("F", bound=Callable[..., Any])
logger = get_logger(__name__)

def task_logger(func: F) -> F:
    """Aspect: Standardized logging for high-level tasks."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        display_name = func.__name__.replace('_', ' ').title()
        logger.info("--- %s Started ---", display_name)
        start_time = time.time()
        
        result = func(*args, **kwargs)
        
        duration = time.time() - start_time
        logger.info("--- %s Finished (Duration: %.2fs) ---", display_name, duration)
        return result
    return cast(F, wrapper)

def command_logger(func: F) -> F:
    """Aspect: Automatically logs shell commands."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        # We assume the first arg is the command list
        if args and isinstance(args[0], list):
            cmd_str = " ".join(str(x) for x in args[0])
            logger.info("[Shell] Executing: %s", cmd_str)
        
        start_time = time.time()
        result = func(*args, **kwargs)
        duration = time.time() - start_time

        logger.info("[Shell] Completed in %.2fs", duration)
        return result
    return cast(F, wrapper)

def exception_handler(func: F) -> F:
    """Aspect: Centralizes error reporting."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except subprocess.CalledProcessError as e:
            logger.error("[Error] Process failed in '%s': %s", func.__name__, e)
            return None
        except Exception as e:
            logger.exception("[Fatal] Unexpected error in '%s': %s", func.__name__, e)
            sys.exit(1)
    return cast(F, wrapper)