import pytest

from conftest import write_module
from odoo_traceback_doctor.addons_index import AddonsIndex, AddonsRoot, SourceAccessError


def test_demo_module_is_discovered(demo_index):
    module = demo_index.modules["library_loans"]
    assert module.kind == "custom"
    assert module.odoo_version == "18.0"
    assert module.depends == ("base", "web")


def test_model_classes_fields_and_methods(demo_index):
    [book] = demo_index.classes_for_model("library.book")
    assert book.file == "library_loans/models/library_book.py"
    assert book.defines_model
    assert book.fields["is_available"].compute == "_compute_is_available"
    assert book.fields["loan_ids"].comodel == "library.loan"
    method = book.methods["_compute_is_available"]
    assert (method.start_line, method.line) == (15, 16)
    assert method.decorators == ("api.depends('loan_ids.state')",)  # ast.unparse normalizes quotes


def test_module_for_container_path(demo_index):
    module, rel_path = demo_index.module_for_path("/mnt/extra-addons/library_loans/models/library_loan.py")
    assert (module.name, rel_path) == ("library_loans", "models/library_loan.py")
    assert demo_index.module_for_path("/usr/lib/python3/dist-packages/odoo/http.py") is None
    assert demo_index.module_for_path("/x/library_loans/models/missing.py") is None


def test_inherit_only_class_and_function_compute(tmp_path):
    write_module(tmp_path, "my_ext", {"models/partner.py": (
        "from odoo import fields, models\n"
        "def _compute_score(self):\n    pass\n"
        "class Partner(models.Model):\n"
        "    _inherit = ['res.partner', 'mail.thread']\n"
        "    score = fields.Integer(compute=_compute_score)\n"
    )})
    index = AddonsIndex([AddonsRoot(tmp_path)])
    [partner] = index.classes_for_model("res.partner")
    assert not partner.defines_model
    assert partner.inherit == ("res.partner", "mail.thread")
    assert partner.fields["score"].compute == "_compute_score"
    assert index.classes_for_model("mail.thread") == []


def test_broken_files_are_ignored(tmp_path):
    write_module(tmp_path, "broken", {"models/a.py": "class X(:\n  _name = 'x.y'\n"}, manifest="{not valid")
    index = AddonsIndex([AddonsRoot(tmp_path)])
    assert index.modules["broken"].manifest == {}
    assert index.classes_for_model("x.y") == []


def test_core_detection_third_party_and_first_path_wins(tmp_path):
    core_root = tmp_path / "odoo" / "addons"
    write_module(core_root, "sale", {})
    (tmp_path / "odoo" / "release.py").write_text("version_info = (18, 0)\n", encoding="utf-8")
    oca = tmp_path / "oca"
    write_module(oca, "sale", {})
    write_module(oca, "sale_extra", {})
    index = AddonsIndex.from_paths(f"{core_root},{oca}", third_party=[str(oca)])
    assert index.modules["sale"].kind == "core"
    assert index.modules["sale"].path == (core_root / "sale").resolve()
    assert index.modules["sale_extra"].kind == "third_party"


def test_reading_outside_the_module_is_blocked(tmp_path):
    write_module(tmp_path, "my_mod", {"models/a.py": "x = 1\n"})
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    index = AddonsIndex([AddonsRoot(tmp_path)])
    module = index.modules["my_mod"]
    assert index.read_lines(module, "models/a.py", 1, 5) == [(1, "x = 1")]
    with pytest.raises(SourceAccessError):
        index.read_lines(module, "../secret.txt", 1, 1)


def test_invalid_configuration(tmp_path):
    with pytest.raises(FileNotFoundError):
        AddonsIndex([AddonsRoot(tmp_path / "missing")])
    with pytest.raises(ValueError):
        AddonsIndex([AddonsRoot(tmp_path, "vendor")])
