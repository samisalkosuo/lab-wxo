"""Put the repo's `src/` folder on sys.path when `wxodemo` is not installed.

The apps reuse `wxodemo.config` and `wxodemo.chats`. When the repo was installed with
`pip install -e .` nothing is needed; otherwise this makes `python -m citizen_chat` work from
`apps/citizen-chat` without any setup.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

# citizen_chat/_bootstrap.py -> citizen_chat -> citizen-chat -> apps -> repo root
_REPO_ROOT = Path(__file__).resolve().parents[3]


def ensure_src_on_path() -> None:
    """Make `import wxodemo` resolve to the package in `src/`, not to the root wxodemo.py."""
    try:
        spec = importlib.util.find_spec("wxodemo")
    except (ImportError, ValueError):
        spec = None
    if spec is not None and spec.submodule_search_locations is not None:
        return  # the package is installed or already importable
    src = _REPO_ROOT / "src"
    if src.is_dir():
        # In front of everything, so the package wins over the root-level wxodemo.py script.
        if str(src) in sys.path:
            sys.path.remove(str(src))
        sys.path.insert(0, str(src))
    sys.modules.pop("wxodemo", None)  # drop a non-package module of the same name, if loaded
