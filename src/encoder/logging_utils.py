import logging
from pathlib import Path
from typing import Any, Mapping

DEFAULT_LEVEL = "INFO"
MAX_LOG_LINE = 500


def _resolve_level(level_name: str | None) -> int:
    if not level_name:
        return logging.INFO

    resolved = logging.getLevelName(level_name.upper())
    return resolved if isinstance(resolved, int) else logging.INFO


def _resolve_effective_level(
    config_level: str | None,
    cli_level: str | None,
    quiet: bool = False,
    verbose_count: int = 0,
) -> int:
    if cli_level:
        return _resolve_level(cli_level)

    if quiet:
        return logging.WARNING

    if verbose_count >= 2:
        return logging.DEBUG

    if verbose_count == 1:
        return logging.INFO

    return _resolve_level(config_level or DEFAULT_LEVEL)


def compact_text(value: object, limit: int = MAX_LOG_LINE) -> str:
    text = " ".join(str(value).split())
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3]}..."


def configure_logging(
    config: Mapping[str, Any] | None = None,
    cli_level: str | None = None,
    quiet: bool = False,
    verbose_count: int = 0,
) -> None:
    general_cfg = (config or {}).get("general", {}) if isinstance(config, Mapping) else {}
    config_level = str(general_cfg.get("log_level") or DEFAULT_LEVEL)
    level = _resolve_effective_level(config_level, cli_level, quiet=quiet, verbose_count=verbose_count)

    logger = logging.getLogger("av1_encoder")
    logger.setLevel(level)
    logger.propagate = False

    logger.handlers.clear()

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(level)
    console_format = "%(levelname).1s %(message)s"
    if level <= logging.DEBUG:
        console_format = "%(asctime)s %(levelname).1s %(name)s %(message)s"
    stream_handler.setFormatter(logging.Formatter(console_format, datefmt="%H:%M:%S"))
    logger.addHandler(stream_handler)

    log_file = general_cfg.get("log_file")
    if log_file:
        file_path = Path(log_file)
        if not file_path.is_absolute():
            base_dir = Path(str(general_cfg.get("output_dir") or "."))
            file_path = base_dir / file_path

        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(file_path, encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname).1s %(name)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
        )
        logger.addHandler(file_handler)

    logging.captureWarnings(True)
    logging.getLogger("py.warnings").setLevel(logging.WARNING)
    logger.debug("logging level=%s", logging.getLevelName(level))


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"av1_encoder.{name}")
