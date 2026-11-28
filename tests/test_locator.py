import pytest

from conftest import BUG_NAMES, load_bug, write_module
from odoo_traceback_doctor.addons_index import AddonsIndex, AddonsRoot
from odoo_traceback_doctor.locator import locate
from odoo_traceback_doctor.traceback_parser import parse_traceback


@pytest.mark.parametrize("name", BUG_NAMES)
def test_every_demo_bug_is_located(name, demo_index):
    text, expected = load_bug(name)
    location = locate(parse_traceback(text), demo_index).location
    assert location is not None
    assert location.module == expected["module"]
    assert location.module_kind == "custom"
    assert location.file == expected["file"]
    assert location.line == expected["line"]
    assert location.model == expected["model"]
    assert location.method == expected["method"]
    assert location.located_from == expected.get("located_from", "frame")
    assert location.odoo_version == expected["odoo_version"]


def test_source_marks_the_error_line(demo_index):
    text, _ = load_bug("01-attribute-error")
    source = locate(parse_traceback(text), demo_index).location.source
    assert "def action_confirm(self):" in source
    assert ">   26 |" in source
    assert "def action_return" not in source


def test_compute_located_from_message_includes_decorator(demo_index):
    text, _ = load_bug("04-compute-not-assigned")
    result = locate(parse_traceback(text), demo_index)
    assert result.location.frame_index is None
    assert '@api.depends("loan_ids.state")' in result.location.source
    assert result.notes


def test_frames_are_classified(demo_index):
    text, _ = load_bug("05-zero-division-report")
    origins = [f.origin for f in locate(parse_traceback(text), demo_index).frames]
    assert origins[-1] == "custom"
    assert "framework" in origins  # odoo/http.py
    assert "core" in origins       # odoo/addons/base/...


def test_core_only_traceback_falls_back_to_core_frame(tmp_path):
    core_root = tmp_path / "odoo" / "addons"
    write_module(core_root, "base", {"models/res_partner.py": (
        "from odoo import models\n"
        "class Partner(models.Model):\n"
        "    _name = 'res.partner'\n"
        "    def write(self, vals):\n"
        "        raise ValueError('boom')\n"
    )})
    (tmp_path / "odoo" / "release.py").write_text("", encoding="utf-8")
    index = AddonsIndex([AddonsRoot(core_root)])
    text = ('Traceback (most recent call last):\n'
            '  File "/usr/lib/python3/dist-packages/odoo/addons/base/models/res_partner.py", line 5, in write\n'
            "    raise ValueError('boom')\n"
            'ValueError: boom\n')
    result = locate(parse_traceback(text), index)
    assert result.location.located_from == "core_frame"
    assert (result.location.model, result.location.method) == ("res.partner", "write")


def test_unknown_paths_return_no_location(demo_index):
    text = ('Traceback (most recent call last):\n'
            '  File "/srv/other/thing.py", line 1, in <module>\n'
            'KeyError: 1\n')
    result = locate(parse_traceback(text), demo_index)
    assert result.location is None
    assert "ODOO_ADDONS_PATH" in result.notes[0]
