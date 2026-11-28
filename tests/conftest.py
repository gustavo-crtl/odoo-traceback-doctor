import json
from pathlib import Path

import pytest

from odoo_traceback_doctor.addons_index import AddonsIndex, AddonsRoot

ROOT = Path(__file__).resolve().parent.parent
DEMO_ADDONS = ROOT / "demo" / "addons"
BUGS_DIR = Path(__file__).resolve().parent / "fixtures" / "bugs"
BUG_NAMES = sorted(p.name for p in BUGS_DIR.iterdir() if p.is_dir())


def load_bug(name: str) -> tuple[str, dict]:
    folder = BUGS_DIR / name
    expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    return (folder / expected["input"]).read_text(encoding="utf-8"), expected


@pytest.fixture(scope="session")
def demo_index() -> AddonsIndex:
    return AddonsIndex([AddonsRoot(DEMO_ADDONS)])


def write_module(root: Path, name: str, files: dict[str, str], manifest: str | None = None) -> Path:
    """Create a fake addon under `root` for edge-case tests."""
    module = root / name
    module.mkdir(parents=True)
    (module / "__manifest__.py").write_text(
        manifest if manifest is not None else "{'name': 'x', 'version': '17.0.1.0.0', 'depends': ['base']}",
        encoding="utf-8",
    )
    for rel_path, content in files.items():
        target = module / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return module
