"""Load the modules that need no Home Assistant, without loading the rest.

Importing `custom_components.powerwall_recall_cost.model` normally runs the
package `__init__.py`, which imports Home Assistant. A stand-in package whose
`__path__` points at the component directory avoids that, so these modules
are checked with nothing but the standard library installed.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

PACKAGE = "prc_pure"
SOURCE = Path(__file__).resolve().parents[1] / "custom_components" / "powerwall_recall_cost"


def load(name: str) -> types.ModuleType:
    if PACKAGE not in sys.modules:
        stub = types.ModuleType(PACKAGE)
        stub.__path__ = [str(SOURCE)]
        sys.modules[PACKAGE] = stub
    full = f"{PACKAGE}.{name}"
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, SOURCE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[full] = module
    spec.loader.exec_module(module)
    return module
