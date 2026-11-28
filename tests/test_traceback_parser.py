import pytest

from conftest import BUG_NAMES, load_bug
from odoo_traceback_doctor.traceback_parser import MAX_INPUT_CHARS, TracebackParseError, parse_traceback

SIMPLE = '''Traceback (most recent call last):
  File "/opt/odoo/custom/my_mod/models/a.py", line 10, in run
    x = 1 / 0
        ~~^~~
ZeroDivisionError: division by zero
'''


@pytest.mark.parametrize("name", BUG_NAMES)
def test_real_tracebacks_are_parsed(name):
    text, expected = load_bug(name)
    parsed = parse_traceback(text)
    assert parsed.error_type == expected["error_type"]
    assert parsed.frames, "every real traceback has frames"
    assert not parsed.truncated


def test_code_line_is_kept_and_carets_are_skipped():
    text, _ = load_bug("01-attribute-error")
    last = parse_traceback(text).frames[-1]
    assert last.path == "/mnt/extra-addons/library_loans/models/library_loan.py"
    assert (last.line, last.function) == (26, "action_confirm")
    assert last.code.startswith('"reference":')
    assert parse_traceback(text).message == "'library.book' object has no attribute 'isbn13'"


def test_server_log_header_is_extracted():
    text, _ = load_bug("05-zero-division-report")
    parsed = parse_traceback(text)
    assert parsed.log_record["level"] == "ERROR"
    assert parsed.log_record["db"] == "demo"
    assert parsed.log_record["logger"] == "odoo.http"
    assert parsed.message == "division by zero"


def test_multiline_message_and_dotted_type():
    text, _ = load_bug("06-access-error")
    parsed = parse_traceback(text)
    assert parsed.error.short_type == "AccessError"
    assert parsed.message.startswith("You are not allowed to create 'Library Late Fee'")
    assert "- Library / Manager" in parsed.message
    assert parsed.message.endswith("Contact your administrator to request access if necessary.")


def test_text_without_traceback_raises():
    with pytest.raises(TracebackParseError):
        parse_traceback("2026-11-28 00:00:00,000 1 INFO demo odoo: all good")


def test_chained_exceptions_keep_causes():
    text = SIMPLE + "\nDuring handling of the above exception, another exception occurred:\n\n" + SIMPLE.replace(
        "ZeroDivisionError: division by zero", "odoo.exceptions.UserError: Wrapped")
    parsed = parse_traceback(text)
    assert parsed.error_type == "odoo.exceptions.UserError"
    assert [c.error_type for c in parsed.causes] == ["ZeroDivisionError"]


def test_unrelated_tracebacks_in_a_log_use_the_last_one():
    other = SIMPLE.replace("ZeroDivisionError: division by zero", "KeyError: 'x'")
    log = ("2026-11-28 00:00:00,000 1 ERROR demo odoo.http: first\n" + other +
           "2026-11-28 00:00:01,000 1 ERROR demo odoo.http: second\n" + SIMPLE)
    parsed = parse_traceback(log)
    assert parsed.error_type == "ZeroDivisionError"
    assert parsed.causes == ()
    assert parsed.log_record["message"] == "second"


def test_docker_compose_prefixes_are_removed():
    text = "\n".join(f"odoo-1  | {line}" for line in SIMPLE.splitlines())
    parsed = parse_traceback(text)
    assert parsed.frames[0].path == "/opt/odoo/custom/my_mod/models/a.py"
    assert parsed.error_type == "ZeroDivisionError"


def test_escaped_rpc_fault_string():
    escaped = SIMPLE.replace("\n", "\\n").replace("'", "\\'")
    parsed = parse_traceback(f"<Fault 1: '{escaped}'>")
    assert parsed.frames[0].line == 10
    assert (parsed.error_type, parsed.message) == ("ZeroDivisionError", "division by zero")


def test_huge_input_keeps_the_tail():
    parsed = parse_traceback("noise\n" * (MAX_INPUT_CHARS // 3) + SIMPLE)
    assert parsed.truncated
    assert parsed.error_type == "ZeroDivisionError"


def test_windows_paths_and_exception_without_message():
    text = ('Traceback (most recent call last):\n'
            '  File "C:\\odoo\\custom\\my_mod\\models\\a.py", line 3, in <module>\n'
            '    raise StopIteration\n'
            'StopIteration\n')
    parsed = parse_traceback(text)
    assert parsed.frames[0].path == "C:\\odoo\\custom\\my_mod\\models\\a.py"
    assert (parsed.error_type, parsed.message) == ("StopIteration", "")


def test_odoo_version_from_log_banner():
    text = "2026-11-28 00:00:00,000 1 INFO ? odoo: Odoo version 17.0-20240101\n" + SIMPLE
    assert parse_traceback(text).odoo_version == "17.0"
