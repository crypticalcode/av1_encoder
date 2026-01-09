import functools
import subprocess
import sys
import time
from typing import Any, Callable, TypeVar, cast

# Define a generic type for functions so Mypy knows the decorator preserves signatures
F = TypeVar("F", bound=Callable[..., Any])

def task_logger(func: F) -> F:
    """Aspect: Standardized logging for high-level tasks."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        display_name = func.__name__.replace('_', ' ').title()
        print(f"--- {display_name} Started ---")
        start_time = time.time()
        
        result = func(*args, **kwargs)
        
        duration = time.time() - start_time
        print(f"--- {display_name} Finished (Duration: {duration:.2f}s) ---\n")
        return result
    return cast(F, wrapper)

def command_logger(func: F) -> F:
    """Aspect: Automatically logs shell commands."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        # We assume the first arg is the command list
        if args and isinstance(args[0], list):
            cmd_str = " ".join(str(x) for x in args[0])
            print(f"\n[Shell] Executing: {cmd_str}")
        
        start_time = time.time()
        result = func(*args, **kwargs)
        duration = time.time() - start_time
        
        print(f"[Shell] Completed in {duration:.2f}s")
        return result
    return cast(F, wrapper)

def exception_handler(func: F) -> F:
    """Aspect: Centralizes error reporting."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except subprocess.CalledProcessError as e:
            print(f"   [Error] Process failed in '{func.__name__}':\n   {e}")
            return None
        except Exception as e:
            print(f"   [Fatal] Unexpected error in '{func.__name__}': {e}")
            sys.exit(1)
    return cast(F, wrapper)