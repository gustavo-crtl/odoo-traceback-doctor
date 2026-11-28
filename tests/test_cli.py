import io
import json

from conftest import BUGS_DIR, DEMO_ADDONS
from odoo_traceback_doctor.cli import main


def test_diagnose_markdown(capsys):
    code = main(["--addons-path", str(DEMO_ADDONS), "diagnose",
                 str(BUGS_DIR / "01-attribute-error" / "traceback.txt")])
    out = capsys.readouterr().out
    assert code == 0
    assert "# Odoo error diagnosis" in out
    assert "`library_loans/models/library_loan.py:26`" in out
    assert "## Fix by inheritance: module `library_loans_fix`" in out
    assert "Confidence: **HIGH**" in out


def test_diagnose_json_from_stdin(capsys, monkeypatch):
    text = (BUGS_DIR / "05-zero-division-report" / "log.txt").read_text(encoding="utf-8")
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    code = main(["--addons-path", str(DEMO_ADDONS), "diagnose", "--format", "json", "--fix-module", "my_fix"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0
    assert data["error"]["category"] == "zero_division"
    assert data["fix"]["module_name"] == "my_fix"


def test_model_and_source_commands(capsys):
    assert main(["--addons-path", str(DEMO_ADDONS), "model", "library.book"]) == 0
    assert json.loads(capsys.readouterr().out)["classes"][0]["class_name"] == "LibraryBook"
    assert main(["--addons-path", str(DEMO_ADDONS), "source", "library_loans/models/library_book.py",
                 "--start", "16", "--end", "16"]) == 0
    assert "def _compute_is_available" in capsys.readouterr().out


def test_expected_errors_exit_with_code_2(capsys, monkeypatch, tmp_path):
    monkeypatch.delenv("ODOO_ADDONS_PATH", raising=False)
    assert main(["diagnose", str(tmp_path / "x.txt")]) == 2
    assert "No addons path configured" in capsys.readouterr().err

    no_traceback = tmp_path / "log.txt"
    no_traceback.write_text("all good\n", encoding="utf-8")
    assert main(["--addons-path", str(DEMO_ADDONS), "diagnose", str(no_traceback)]) == 2
    assert "No Python traceback found" in capsys.readouterr().err
