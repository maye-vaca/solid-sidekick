"""Standard-library entry point for Bambu project modifier creation and editing."""

import importlib.util
from pathlib import Path


_path = Path(__file__).with_name("foundation") / "cadkit" / "bambu.py"
_spec = importlib.util.spec_from_file_location("cadkit_bambu", _path)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
globals().update({name: getattr(_module, name) for name in (
    "CORE", "PRODUCTION", "MODEL", "SETTINGS", "PROJECT", "RELATIONS", "REL", "CONTENT",
    "MODEL_REL", "MODEL_TYPE", "PLAN_FIELDS", "LIMITS", "digest", "edit_project", "main",
)})


if __name__ == "__main__":
    main()
