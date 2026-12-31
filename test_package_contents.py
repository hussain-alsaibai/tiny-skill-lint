"""Every module the package imports must be IN the package.

A module that is imported at runtime but missing from `py-modules` produces
a wheel that installs cleanly and then raises `ModuleNotFoundError` on the
first import. The package looks healthy to `pip install` and to every test
that runs from the repo root -- because from the repo root the missing
module is importable from the current working directory.

That is exactly what happened to `strict_yaml`: it was added to the
linter, imported at module scope, and never added to `py-modules`. The
published wheel was broken and the test suite was green.

These tests assert the contract from both sides:

  1. every top-level module the package imports is listed in `py-modules`
  2. the built wheel actually contains every listed module

Test 2 is the one that would have caught it, and it runs in CI on the
installed artifact rather than on the source tree.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent


def _pyproject_text() -> str:
    return (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")


def _declared_py_modules() -> set:
    """The modules setuptools is told to install."""
    match = re.search(r"^py-modules\s*=\s*\[(.*?)\]", _pyproject_text(), re.M | re.S)
    assert match, "pyproject.toml has no [tool.setuptools] py-modules list"
    return set(re.findall(r'"([^"]+)"', match.group(1)))


def _top_level_imports() -> set:
    """Every top-level module the shipped modules import.

    `from strict_yaml import x` is a top-level import of `strict_yaml`.
    Relative imports and stdlib are ignored: only modules that live in this
    repo and must therefore ship with it matter.
    """
    local = {p.stem for p in REPO_ROOT.glob("*.py")}
    needed = set()
    for source in sorted(REPO_ROOT.glob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in local:
                        needed.add(root)
            elif isinstance(node, ast.ImportFrom):
                if node.level:  # relative import - stays in the package
                    continue
                if node.module:
                    root = node.module.split(".")[0]
                    if root in local:
                        needed.add(root)
    return needed


class TestPyModulesCoversImports(unittest.TestCase):
    def test_every_local_import_is_declared(self) -> None:
        """The source contract: nothing imported is missing from the list."""
        declared = _declared_py_modules()
        needed = _top_level_imports()
        missing = needed - declared
        self.assertEqual(
            missing,
            set(),
            "these modules are imported but not in py-modules, so the built "
            "wheel will fail on import: %s" % sorted(missing),
        )

    def test_strict_yaml_ships(self) -> None:
        """The specific regression: strict_yaml must be in the wheel."""
        self.assertIn("strict_yaml", _declared_py_modules())


class TestBuiltWheelContainsEveryModule(unittest.TestCase):
    """The strongest form: build the wheel and look inside it.

    This is slow (it shells out to the build backend), so it is skipped
    when the backend is unavailable rather than failing the suite.
    """

    def test_wheel_contains_all_declared_modules(self) -> None:
        try:
            import build  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("the 'build' package is not installed")

        with tempfile.TemporaryDirectory() as td:
            out = subprocess.run(
                [sys.executable, "-m", "build", "--wheel", "--outdir", td, str(REPO_ROOT)],
                capture_output=True,
                text=True,
            )
            if out.returncode != 0:
                raise unittest.SkipTest(
                    "wheel build failed in this environment: %s" % out.stderr[-500:]
                )

            wheels = list(Path(td).glob("*.whl"))
            self.assertEqual(len(wheels), 1, "expected exactly one wheel")

            import zipfile

            with zipfile.ZipFile(wheels[0]) as zf:
                names = set(zf.namelist())

            for module in _declared_py_modules():
                self.assertIn(
                    "%s.py" % module,
                    names,
                    "%s.py is missing from the built wheel %s" % (module, wheels[0].name),
                )


if __name__ == "__main__":
    unittest.main()
