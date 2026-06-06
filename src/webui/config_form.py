"""Build the config form from the seed TOML and coerce it back to typed TOML.

The form seeds its fields and *types* from ``settings.example.toml`` (the repo
ships no ``defaults.toml``). Each field's target type is inferred from its seed
value, so numeric ``[video.params]`` round-trip as numbers and
``[audio].languages`` round-trips as a list. A few rate-control fields that are
commented out in the seed (``crf``/``method``/``target_quality``/``probe_slow``)
are added explicitly so the UI can expose them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:  # Python < 3.11
    import tomli as tomllib

import tomli_w

from . import settings


class FormError(ValueError):
    """A user-facing form/coercion error (bad number, invalid config, ...)."""


@dataclass
class FieldSpec:
    path: str  # dotted path, e.g. "video.params.enable-variance-boost"
    section: str  # group key, e.g. "video.params"
    key: str  # leaf key, e.g. "enable-variance-boost"
    type: str  # bool | int | float | str | list
    default: Any
    help: str = ""

    def render_value(self) -> str:
        """String used to pre-fill a text/number input."""
        if self.default is None:
            return ""
        if self.type == "list":
            return ", ".join(str(x) for x in self.default)
        if self.type == "bool":
            return "true" if self.default else "false"
        return str(self.default)

    @property
    def checked(self) -> bool:
        return self.type == "bool" and bool(self.default)


def _infer_type(value: Any) -> str:
    # bool before int: bool is a subclass of int.
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, list):
        return "list"
    return "str"


def _walk(prefix: str, table: dict[str, Any], groups: dict[str, list[FieldSpec]]) -> None:
    group = groups.setdefault(prefix, [])
    for key, value in table.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            _walk(path, value, groups)
        else:
            group.append(
                FieldSpec(path=path, section=prefix, key=key, type=_infer_type(value), default=value)
            )


# Rate-control fields commented out in the seed but worth exposing.
def _inject_extras(groups: dict[str, list[FieldSpec]]) -> None:
    groups.setdefault("general", []).append(
        FieldSpec(
            "general.test_range", "general", "test_range", "str", None,
            help="Quick test: encode only this scene range (e.g. 0:2). Blank = full encode.",
        )
    )
    groups.setdefault("video", []).extend(
        [
            FieldSpec("video.method", "video", "method", "str", None,
                      help="Target-quality metric: ssimulacra2 or vmaf. Blank = fixed CRF."),
            FieldSpec("video.target_quality", "video", "target_quality", "int", None,
                      help="Target quality score (e.g. 80). Blank = fixed CRF."),
            FieldSpec("video.probe_slow", "video", "probe_slow", "bool", False,
                      help="High-accuracy probing (slower)."),
        ]
    )
    params = groups.setdefault("video.params", [])
    params.insert(0, FieldSpec("video.params.crf", "video.params", "crf", "int", None,
                               help="Fixed-CRF quality (lower = better). Ignored if target_quality is set."))


def build_groups(seed_path: Path | None = None) -> dict[str, list[FieldSpec]]:
    """Ordered mapping of ``section -> [FieldSpec]`` parsed from the seed TOML."""
    path = seed_path or settings.seed_toml()
    with open(path, "rb") as fh:
        seed = tomllib.load(fh)

    groups: dict[str, list[FieldSpec]] = {}
    _walk("", seed, groups)
    groups.pop("", None)  # top level holds only tables
    _inject_extras(groups)
    # Drop any group that ended up empty.
    return {section: fields for section, fields in groups.items() if fields}


def build_fields(seed_path: Path | None = None) -> list[FieldSpec]:
    fields: list[FieldSpec] = []
    for group in build_groups(seed_path).values():
        fields.extend(group)
    return fields


def _truthy(raw: Any) -> bool:
    return str(raw).strip().lower() in ("true", "on", "1", "yes")


def _coerce_scalar(raw: str, type_: str, path: str) -> Any:
    raw = raw.strip()
    try:
        if type_ == "int":
            return int(raw)
        if type_ == "float":
            return float(raw)
        if type_ == "list":
            return [item.strip() for item in raw.split(",") if item.strip()]
    except ValueError as exc:
        raise FormError(f"{path}: expected {type_}, got {raw!r}") from exc
    return raw


def _set_path(config: dict[str, Any], dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    node = config
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def coerce_form(form: dict[str, str], fields: list[FieldSpec] | None = None) -> dict[str, Any]:
    """Turn a submitted ``{path: str}`` mapping into a typed nested config dict.

    Empty non-bool fields are omitted (so commented-out seed fields stay absent
    and fall back to the encoder's own defaults at merge time).
    """
    specs = fields if fields is not None else build_fields()
    config: dict[str, Any] = {}
    for spec in specs:
        if spec.type == "bool":
            _set_path(config, spec.path, _truthy(form.get(spec.path)))
            continue
        raw = form.get(spec.path)
        if raw is None or str(raw).strip() == "":
            continue
        _set_path(config, spec.path, _coerce_scalar(str(raw), spec.type, spec.path))
    return config


def to_toml(config: dict[str, Any]) -> str:
    return tomli_w.dumps(config)


@dataclass
class ValidationResult:
    ok: bool
    skipped: bool = False
    message: str | None = None


def validate_config(config: dict[str, Any]) -> ValidationResult:
    """Serialize a config dict to a temp file and validate it (see :func:`validate`)."""
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False, encoding="utf-8") as tmp:
        tmp.write(to_toml(config))
        tmp_path = Path(tmp.name)
    try:
        return validate(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def validate(config_path: Path) -> ValidationResult:
    """Best-effort validation via the encoder's own ``load_config``.

    Returns ``ok`` when the config loads. When ``defaults.toml`` is not installed
    (CI / fresh checkout), validation is *skipped* rather than failed.
    """
    from argparse import Namespace

    # Imported lazily so the web package stays importable without the encoder's
    # heavy optional deps.
    from encoder import config as encoder_config
    from encoder.aspects import EncoderError

    try:
        encoder_config.load_config(Namespace(config_file=str(config_path)))
    except EncoderError as exc:
        if "defaults_missing" in str(exc):
            return ValidationResult(ok=True, skipped=True,
                                    message="validation skipped (defaults.toml not installed)")
        return ValidationResult(ok=False, message=str(exc))
    except Exception as exc:  # noqa: BLE001 - surface anything else as a form error
        return ValidationResult(ok=False, message=f"{type(exc).__name__}: {exc}")
    return ValidationResult(ok=True)
