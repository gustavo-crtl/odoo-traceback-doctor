import ast
import json

import pytest

from conftest import BUG_NAMES, load_bug, write_module
from odoo_traceback_doctor.addons_index import AddonsIndex, AddonsRoot
from odoo_traceback_doctor.diagnosis import diagnose


@pytest.mark.parametrize("name", BUG_NAMES)
def test_skeleton_is_a_valid_module(name, demo_index):
    text, expected = load_bug(name)
    fix = diagnose(text, demo_index).fix
    assert fix.module_name == "library_loans_fix"
    manifest = ast.literal_eval(fix.files["__manifest__.py"])
    assert "library_loans" in manifest["depends"]
    assert manifest["version"].startswith("18.0.")
    for path, content in fix.files.items():
        if path.endswith(".py"):
            ast.parse(content)  # every generated Python file must compile


@pytest.mark.parametrize("name", [n for n in BUG_NAMES if n != "06-access-error"])
def test_method_override_targets_expected_model_and_method(name, demo_index):
    text, expected = load_bug(name)
    fix = diagnose(text, demo_index).fix
    [python] = [c for p, c in fix.files.items() if p.startswith("models/") and p != "models/__init__.py"]
    tree = ast.parse(python)
    [cls] = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    inherit = next(s.value.value for s in cls.body if isinstance(s, ast.Assign) and s.targets[0].id == "_inherit")
    assert inherit == expected["fix"]["model"]
    assert expected["fix"]["method"] in [n.name for n in cls.body if isinstance(n, ast.FunctionDef)]
    assert "# FIX (" in python


def test_fix_marker_sits_on_the_error_line(demo_index):
    python = diagnose(load_bug("01-attribute-error")[0], demo_index).fix.files["models/library_loan.py"]
    lines = python.splitlines()
    marker = next(i for i, line in enumerate(lines) if "# FIX (" in line)
    assert "isbn13" in lines[marker + 1]
    assert 'class LibraryLoan(models.Model):' in python
    assert "from odoo import fields, models" in python


def test_fix_marker_moves_to_the_wrong_domain_leaf(demo_index):
    python = diagnose(load_bug("03-invalid-domain-field")[0], demo_index).fix.files["models/library_book.py"]
    lines = python.splitlines()
    marker = next(i for i, line in enumerate(lines) if "# FIX (" in line)
    assert lines[marker + 1].strip() == '("book", "=", self.id),'


def test_compute_skeleton_keeps_decorator(demo_index):
    python = diagnose(load_bug("04-compute-not-assigned")[0], demo_index).fix.files["models/library_book.py"]
    assert "    @api.depends('loan_ids.state')" in python or '    @api.depends("loan_ids.state")' in python
    assert "from odoo import api, fields, models" in python


def test_report_skeleton_keeps_abstract_model(demo_index):
    python = diagnose(load_bug("05-zero-division-report")[0], demo_index).fix.files["models/report_book_stats.py"]
    assert "class ReportBookStats(models.AbstractModel):" in python


def test_access_rights_skeleton_matches_expected_fix(demo_index):
    fix = diagnose(load_bug("06-access-error")[0], demo_index).fix
    rows = fix.files["security/ir.model.access.csv"].strip().splitlines()
    header, row = rows[0].split(","), rows[1].split(",")
    values = dict(zip(header, row))
    assert values["model_id:id"] == "library_loans.model_library_fine"
    assert values["group_id:id"] == "library_loans.group_library_user"
    assert (values["perm_read"], values["perm_create"], values["perm_write"], values["perm_unlink"]) == ("1", "1", "0", "0")
    assert ast.literal_eval(fix.files["__manifest__.py"])["data"] == ["security/ir.model.access.csv"]


def test_relative_imports_become_absolute(tmp_path):
    write_module(tmp_path, "my_mod", {"models/a.py": (
        "from odoo import models\n"
        "from ..tools import helpers\n"
        "from . import b\n"
        "class A(models.Model):\n"
        "    _name = 'my.a'\n"
        "    def run(self):\n"
        "        return 1 / 0\n"
    )})
    index = AddonsIndex([AddonsRoot(tmp_path)])
    text = ('Traceback (most recent call last):\n'
            '  File "/x/my_mod/models/a.py", line 7, in run\n'
            'ZeroDivisionError: division by zero\n')
    diagnosis = diagnose(text, index, fix_module="my_mod_patch")
    python = diagnosis.fix.files["models/a.py"]
    assert "from odoo.addons.my_mod.tools import helpers" in python
    assert "from odoo.addons.my_mod.models import b" in python
    assert ast.literal_eval(diagnosis.fix.files["__manifest__.py"])["version"] == "17.0.1.0.0"


def test_invalid_fix_module_name(demo_index):
    with pytest.raises(ValueError):
        diagnose(load_bug("01-attribute-error")[0], demo_index, fix_module="Bad-Name")


def test_diagnosis_is_json_serializable(demo_index):
    data = diagnose(load_bug("05-zero-division-report")[0], demo_index).to_dict()
    json.dumps(data)
    assert data["confidence"]["level"] == "high"
    assert data["location"]["method"] == "_get_report_values"
    assert len(data["frames"]) <= 12
