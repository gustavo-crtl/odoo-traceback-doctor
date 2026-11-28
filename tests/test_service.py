import pytest

from conftest import DEMO_ADDONS, load_bug
from odoo_traceback_doctor.addons_index import SourceAccessError
from odoo_traceback_doctor.config import Settings
from odoo_traceback_doctor.service import MAX_SOURCE_LINES, DoctorService


@pytest.fixture
def service():
    return DoctorService(Settings((str(DEMO_ADDONS),)))


def test_settings_require_addons_path(monkeypatch):
    monkeypatch.delenv("ODOO_ADDONS_PATH", raising=False)
    with pytest.raises(RuntimeError):
        Settings.from_env()


def test_settings_from_env_and_flag_override(monkeypatch):
    monkeypatch.setenv("ODOO_ADDONS_PATH", "/a,/b")
    monkeypatch.setenv("ODOO_THIRD_PARTY_PATHS", "/b")
    assert Settings.from_env() == Settings(("/a", "/b"), ("/b",))
    assert Settings.from_env(addons_path="/c").addons_path == ("/c",)


def test_analyze_traceback(service):
    data = service.analyze_traceback(load_bug("02-expected-singleton")[0])
    assert data["error"]["category"] == "expected_singleton"
    assert data["location"]["method"] == "action_return"
    assert data["fix"]["module_name"] == "library_loans_fix"


def test_empty_input_is_rejected(service):
    with pytest.raises(ValueError):
        service.analyze_traceback("   ")


def test_find_model(service):
    data = service.find_model("library.loan")
    [cls] = data["classes"]
    assert cls["methods"]["action_confirm"] == 22
    assert cls["fields"]["book_id"] == "Many2one"
    assert len(data["access_rules"]) == 2  # librarian and manager
    with pytest.raises(LookupError):
        service.find_model("no.such.model")


def test_find_model_lists_access_rules(service):
    rules = service.find_model("library.fine")["access_rules"]
    assert {r["group"] for r in rules} == {"library_loans.group_library_user", "library_loans.group_library_manager"}


def test_read_source_is_limited_and_safe(service):
    data = service.read_source("library_loans/models/library_loan.py", 22, 23)
    assert data["source"].splitlines()[0].endswith("def action_confirm(self):")
    long = service.read_source("library_loans/models/library_loan.py", 1, 10_000)
    assert long["end"] - long["start"] < MAX_SOURCE_LINES
    with pytest.raises(SourceAccessError):
        service.read_source("library_loans/../../../pyproject.toml")
    with pytest.raises(LookupError):
        service.read_source("unknown_module/models/x.py")


def test_index_is_rebuilt_per_call():
    calls = []

    def factory():
        calls.append(1)
        return Settings((str(DEMO_ADDONS),)).build_index()

    service = DoctorService(Settings((str(DEMO_ADDONS),)), index_factory=factory)
    service.find_model("library.book")
    service.find_model("library.book")
    assert len(calls) == 2
