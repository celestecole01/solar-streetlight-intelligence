import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _norm(spec: str) -> str:
    return re.sub(r"\s+", "", spec.split("#")[0]).lower().replace("_", "-")


def test_pyproject_and_requirements_declare_the_same_packages():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    declared = {_norm(d) for d in meta["dependencies"]}
    for extra in meta["optional-dependencies"].values():
        declared |= {_norm(d) for d in extra}
    required = {_norm(line) for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.lstrip().startswith("#")}
    assert declared == required, f"only in pyproject: {sorted(declared - required)}; only in requirements: {sorted(required - declared)}"


def test_python_requirement_matches_setup_script():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    setup = (ROOT.parent / "scripts" / "setup.ps1").read_text(encoding="utf-8")
    assert meta["requires-python"] == ">=3.11" and '"3.11"' in setup


def _dotted(d: Path) -> str:
    return ".".join(d.relative_to(ROOT).parts)


def _app_code_dirs() -> list[Path]:
    """Every directory under app/ (and app/ itself) that contains Python files."""
    return [d for d in [ROOT / "app", *(ROOT / "app").rglob("*")]
            if d.is_dir() and d.name != "__pycache__" and any(f.suffix == ".py" for f in d.iterdir())]


def test_every_app_directory_with_code_is_a_regular_package():
    """A folder without __init__.py is silently left out of the wheel by setuptools' find, and the app then fails on import."""
    missing = sorted(_dotted(d) for d in _app_code_dirs() if not (d / "__init__.py").exists())
    assert not missing, f"add __init__.py to: {missing}"


def test_packaging_config_ships_app_and_every_subpackage_only():
    setuptools_cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8")).get("tool", {}).get("setuptools", {})
    packages = setuptools_cfg.get("packages")
    assert isinstance(packages, dict) and "find" in packages, \
        "use [tool.setuptools.packages.find]; a fixed packages = [...] list does not include subpackages"
    include = packages["find"].get("include")
    assert include == ["app*"], f"find.include must be ['app*'] so tests/ and migrations/ stay out, got {include}"
    expected = {_dotted(d) for d in _app_code_dirs()}
    import importlib.util
    if importlib.util.find_spec("setuptools") is not None:     # not installed by default in Python 3.12+ virtual environments
        from setuptools import find_packages
        assert set(find_packages(where=str(ROOT), include=include)) == expected
