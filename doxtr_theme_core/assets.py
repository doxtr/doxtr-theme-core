"""Shared asset helpers (default Doxtr documentation icons) for all renderers."""

from __future__ import annotations

from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
DEFAULT_ICON_NAME = "doxtr_icon.png"
DEFAULT_SMALL_ICON_NAME = "doxtr_icon_small.png"


def get_core_assets_dir() -> Path:
    """Return the shared ``doxtr_theme_core/assets`` directory path."""
    return ASSETS_DIR


def get_core_asset(name: str) -> Path:
    """Return the resolved path to a named asset inside ``doxtr_theme_core/assets``."""
    base = ASSETS_DIR.resolve()
    candidate = (base / name).resolve()
    if candidate != base and base not in candidate.parents:
        raise FileNotFoundError(f"Invalid shared asset path: {name!r}")
    if not candidate.is_file():
        raise FileNotFoundError(f"Shared asset not found: {candidate}")
    return candidate


def get_default_icon_path(*, small: bool = False) -> Path:
    """Return the default Doxtr icon path (``doxtr_icon_small.png`` or ``doxtr_icon.png``)."""
    return get_core_asset(DEFAULT_SMALL_ICON_NAME if small else DEFAULT_ICON_NAME)
