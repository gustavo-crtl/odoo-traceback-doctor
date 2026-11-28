import pytest

from conftest import BUG_NAMES, load_bug
from odoo_traceback_doctor.classifier import assess_confidence, classify
from odoo_traceback_doctor.locator import locate
from odoo_traceback_doctor.traceback_parser import parse_traceback


def run(text, index):
    parsed = parse_traceback(text)
    location = locate(parsed, index).location
    return classify(parsed, index, location), location


def tb(error_line: str) -> str:
    return ('Traceback (most recent call last):\n'
            '  File "/srv/x.py", line 1, in f\n'
            f'{error_line}\n')


@pytest.mark.parametrize("name", BUG_NAMES)
def test_demo_bugs_category_and_high_confidence(name, demo_index):
    text, expected = load_bug(name)
    classification, location = run(text, demo_index)
    assert classification.category == expected["category"]
    assert classification.fix_kind == expected["fix"]["kind"]
    assert assess_confidence(location, classification).level == "high"


def test_missing_field_suggests_the_real_field(demo_index):
    classification, _ = run(load_bug("01-attribute-error")[0], demo_index)
    assert classification.facts["attribute"] == "isbn13"
    assert classification.facts["similar"][0] == "isbn"


def test_invalid_domain_field_suggests_book_id(demo_index):
    classification, _ = run(load_bug("03-invalid-domain-field")[0], demo_index)
    assert classification.facts["field"] == "book"
    assert "book_id" in classification.facts["similar"]


def test_singleton_counts_records(demo_index):
    classification, _ = run(load_bug("02-expected-singleton")[0], demo_index)
    assert classification.facts["record_count"] == 2
    assert any("list view" in hint for hint in classification.hints)


def test_access_error_finds_candidate_group(demo_index):
    classification, _ = run(load_bug("06-access-error")[0], demo_index)
    facts = classification.facts
    assert (facts["model"], facts["operation"]) == ("library.fine", "create")
    assert facts["candidate_groups"] == ["library_loans.group_library_user"]
    assert facts["groups_with_access"] == ["library_loans.group_library_manager"]
    assert facts["allowed_groups_message"] == ["Library / Manager"]


def test_compute_lists_compute_method(demo_index):
    classification, _ = run(load_bug("04-compute-not-assigned")[0], demo_index)
    assert classification.facts["compute_methods"] == ["_compute_is_available"]


@pytest.mark.parametrize("error_line, category", [
    ("odoo.exceptions.AccessError: You are not allowed to modify 'Contact' (res.partner) records.", "access_error"),
    ("odoo.exceptions.AccessError: Uh-oh! Looks like you have stumbled upon some top-secret records.", "record_rule"),
    ("odoo.exceptions.MissingError: Record does not exist or has been deleted.", "missing_record"),
    ("KeyError: 'sale.order'", "model_not_found"),
    ("TypeError: SaleOrder.action_confirm() takes 1 positional argument but 2 were given", "signature_mismatch"),
    ('psycopg2.errors.NotNullViolation: null value in column "name" violates not-null constraint',
     "database_constraint"),
    ("odoo.exceptions.ValidationError: The end date must be after the start date.", "business_rule"),
    ("ValueError: Invalid field 'foo' on model 'res.partner'", "invalid_domain_field"),
    ("KeyError: 'name'", "unknown"),
    ("AttributeError: 'NoneType' object has no attribute 'id'", "unknown"),
])
def test_other_rules(error_line, category, demo_index):
    classification, _ = run(tb(error_line), demo_index)
    assert classification.category == category


def test_access_verb_is_mapped_to_permission(demo_index):
    classification, _ = run(tb("odoo.exceptions.AccessError: You are not allowed to modify 'Contact' "
                               "(res.partner) records."), demo_index)
    assert classification.facts["operation"] == "write"


def test_confidence_levels(demo_index):
    classification, location = run(tb("KeyError: 'name'"), demo_index)
    assert location is None
    assert assess_confidence(location, classification).level == "low"
