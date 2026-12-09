"""Motor 1.11 Minimal Public Starter Kit (Carbon-JAX v3 ComponentSpec: (20, 0) -> (248, 11))."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("_motor111_recipe_v3", Path(__file__).with_name("recipe_v3.py"))
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

CONFIG = _MOD.CONFIG
init = _MOD.init
forward = _MOD.forward
