"""Score the health of exported CMDB configuration items."""

from __future__ import annotations

__version__ = "0.1.0"

from .config import load_config
from .loader import build_inventory, load_inventory
from .scoring import score_inventory

__all__ = ["__version__", "build_inventory", "load_config", "load_inventory", "score_inventory"]
