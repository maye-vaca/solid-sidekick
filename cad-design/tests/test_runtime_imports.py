import os
from pathlib import Path
import subprocess
import sys
import unittest


FOUNDATION = Path(__file__).resolve().parents[1] / "scripts" / "foundation"


class RuntimeImportTests(unittest.TestCase):
    def test_package_import_does_not_require_geometry_dependencies(self):
        code = (
            "import sys; "
            f"sys.path.insert(0, {str(FOUNDATION)!r}); "
            "import cadkit; "
            "assert not {'numpy', 'trimesh', 'manifold3d'} & sys.modules.keys(); "
            "assert cadkit.__all__ == "
            "['Assembly', 'Instance', 'Part', 'Placement', 'VisualRegion']"
        )
        result = subprocess.run(
            [sys.executable, "-S", "-c", code], capture_output=True,
            text=True, timeout=30, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_public_geometry_exports_remain_available(self):
        sys.path.insert(0, str(FOUNDATION))
        try:
            from cadkit import Assembly, Instance, Part, Placement, VisualRegion
            from cadkit.assembly import Assembly as AssemblyImplementation
            from cadkit.regions import VisualRegion as RegionImplementation

            self.assertIs(Assembly, AssemblyImplementation)
            self.assertIs(VisualRegion, RegionImplementation)
            self.assertEqual([Instance.__name__, Part.__name__, Placement.__name__],
                             ["Instance", "Part", "Placement"])
        finally:
            sys.path.remove(str(FOUNDATION))
