import argparse
import logging
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:
    import tomli as tomllib


logger = logging.getLogger("av1_encoder.config")

def load_config(args: argparse.Namespace) -> dict[str, Any]:
    config = {}
    
    # 1. Load TOML File
    config_file = getattr(args, "config_file", None)
    if config_file:
        file_path = Path(config_file)
        if file_path.exists():
            with open(file_path, "rb") as f:
                config = tomllib.load(f)
        else:
            logger.warning("Config file not found: %s", file_path)

    # 2. Merge CLI Overrides (Highest Priority)
    cli_input = getattr(args, "input", None)
    if cli_input:
        config["input"] = str(cli_input)
    
    cli_output = getattr(args, "output", None)
    if cli_output:
        config["output_file"] = str(cli_output)

    cli_log_level = getattr(args, "log_level", None)
    if cli_log_level:
        config.setdefault("general", {})["log_level"] = str(cli_log_level).upper()

    # 3. Normalize 'input' (The Fix)
    # If input wasn't in CLI, but IS in [general], move it to root so main.py finds it
    if "input" not in config:
        if "general" in config and "input" in config["general"]:
            config["input"] = config["general"]["input"]

    return config