import argparse
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:
    import tomli as tomllib

def load_config(args: argparse.Namespace) -> dict[str, Any]:
    config = {}
    
    # 1. Load TOML File
    if args.config_file:
        file_path = Path(args.config_file)
        if file_path.exists():
            with open(file_path, "rb") as f:
                config = tomllib.load(f)
        else:
            print(f"Warning: Config file not found: {file_path}")

    # 2. Merge CLI Overrides (Highest Priority)
    if args.input: 
        config["input"] = str(args.input)
    
    if args.output: 
        config["output_file"] = str(args.output)

    # 3. Normalize 'input' (The Fix)
    # If input wasn't in CLI, but IS in [general], move it to root so main.py finds it
    if "input" not in config:
        if "general" in config and "input" in config["general"]:
            config["input"] = config["general"]["input"]

    return config