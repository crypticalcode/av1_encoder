import argparse
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:
    import tomli as tomllib


from .aspects import EncoderError


def _read_toml(path: Path) -> dict[str, Any]:
    with open(path, "rb") as f:
        return tomllib.load(f)


def _merge_overrides(config: dict[str, Any], overrides: dict[str, Any]) -> None:
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(config.get(key), dict):
            _merge_overrides(config[key], value)
        else:
            config[key] = value


def _load_packaged_defaults() -> dict[str, Any]:
    defaults_path = Path(__file__).with_name("defaults.toml")
    if not defaults_path.exists():
        raise EncoderError(f"config defaults_missing path={defaults_path}")

    return _read_toml(defaults_path)


def load_config(args: argparse.Namespace) -> dict[str, Any]:
    config = _load_packaged_defaults()
    user_config: dict[str, Any] = {}
    file_path = None
    
    # 1. Load TOML File
    config_file = getattr(args, "config_file", None)
    if config_file:
        file_path = Path(config_file)
        if file_path.exists():
            user_config = _read_toml(file_path)
        else:
            raise EncoderError(f"config file_missing path={file_path}")

    # 2. Merge Output Mode Defaults
    mode = user_config.get("general", {}).get("output_mode") or config.get("general", {}).get("output_mode")
    mode_file = (file_path.parent if file_path else Path.cwd()) / "output_modes.toml"
    if mode and mode_file.exists():
        modes = _read_toml(mode_file)
        mode_defaults = modes.get(mode)
        if isinstance(mode_defaults, dict):
            _merge_overrides(config, mode_defaults)
        else:
            raise EncoderError(f"config output_mode_missing mode={mode} path={mode_file}")

    # 3. Merge User Settings
    _merge_overrides(config, user_config)

    # 4. Merge CLI Overrides (Highest Priority)
    cli_input = getattr(args, "input", None)
    if cli_input:
        config["input"] = str(cli_input)
    
    cli_output = getattr(args, "output", None)
    if cli_output:
        config["output_file"] = str(cli_output)

    cli_log_level = getattr(args, "log_level", None)
    if cli_log_level:
        config.setdefault("general", {})["log_level"] = str(cli_log_level).upper()

    # 5. Normalize 'input' (The Fix)
    # If input wasn't in CLI, but IS in [general], move it to root so main.py finds it
    if "input" not in config:
        if "general" in config and "input" in config["general"]:
            config["input"] = config["general"]["input"]

    if "output_folder" not in config:
        if "general" in config and "output_dir" in config["general"]:
            config["output_folder"] = config["general"]["output_dir"]

    return config
