"""Trigger the bugs of the demo addon and capture the real tracebacks.

Usage (Odoo from docker-compose.yml running on port 8070):
    python scripts/trigger_bugs.py capture   # db "demo": every bug must fail
    python scripts/trigger_bugs.py verify    # db "demo_fixed": every call must succeed

`capture` writes tests/fixtures/bugs/<bug>/traceback.txt (and log.txt when the
error only shows up in the server log). Standard library only.

Credentials are the throwaway ones of the local demo database; override them
with ODOO_DEMO_* environment variables if needed.
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "bugs"
CAPTURED = ROOT / "demo" / "captured"

URL = os.environ.get("ODOO_DEMO_URL", "http://127.0.0.1:8070")
ADMIN = (os.environ.get("ODOO_DEMO_ADMIN_LOGIN", "admin"), os.environ.get("ODOO_DEMO_ADMIN_PASSWORD", "admin"))
USER = (os.environ.get("ODOO_DEMO_USER_LOGIN", "demo"), os.environ.get("ODOO_DEMO_USER_PASSWORD", "demo"))

LOG_RECORD = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ \d+ [A-Z]+ ")


class RpcError(Exception):
    def __init__(self, message: str, debug: str) -> None:
        super().__init__(message)
        self.debug = debug


class Session:
    """JSON-RPC session with cookies, so it also works for HTTP routes."""

    def __init__(self, db: str, login: str, password: str) -> None:
        self.db, self.password = db, password
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.uid = self._call("/jsonrpc", {"service": "common", "method": "login",
                                           "args": [db, login, password]})
        if not self.uid:
            raise SystemExit(f"Login failed for '{login}' on database '{db}'.")
        self._call("/web/session/authenticate", {"db": db, "login": login, "password": password})

    def _call(self, path: str, params: dict):
        body = json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}).encode()
        request = urllib.request.Request(URL + path, body, {"Content-Type": "application/json"})
        with self.opener.open(request, timeout=60) as response:
            payload = json.load(response)
        if "error" in payload:
            data = payload["error"].get("data", {})
            raise RpcError(data.get("message", payload["error"].get("message", "")), data.get("debug", ""))
        # Methods that return None come back without a "result" key.
        return payload.get("result")

    def execute(self, model: str, method: str, *args, **kwargs):
        return self._call("/jsonrpc", {"service": "object", "method": "execute_kw",
                                       "args": [self.db, self.uid, self.password, model, method,
                                                list(args), kwargs]})

    def get(self, path: str) -> int:
        try:
            with self.opener.open(URL + path, timeout=60) as response:
                return response.status
        except urllib.error.HTTPError as exc:
            return exc.code


def xmlid(admin: Session, name: str) -> int:
    rows = admin.execute("ir.model.data", "search_read",
                         [("module", "=", "library_loans"), ("name", "=", name)], fields=["res_id"])
    if not rows:
        raise SystemExit(f"Demo record library_loans.{name} not found. Is the addon installed with demo data?")
    return rows[0]["res_id"]


def build_bugs(admin: Session, user: Session) -> list[tuple[str, object]]:
    """Each bug is (folder name, callable). The callable raises RpcError or returns an HTTP status."""
    loan_draft = xmlid(admin, "loan_inner_sea_ana")
    loan_overdue_a = xmlid(admin, "loan_orchard_ana")
    loan_overdue_b = xmlid(admin, "loan_inner_sea_bruno")
    book_with_loans = xmlid(admin, "book_orchard")
    book_without_loans = xmlid(admin, "book_lighthouses")
    return [
        ("01-attribute-error", lambda: admin.execute("library.loan", "action_confirm", [loan_draft])),
        ("02-expected-singleton", lambda: admin.execute("library.loan", "action_return",
                                                         [loan_overdue_a, loan_overdue_b])),
        ("03-invalid-domain-field", lambda: admin.execute("library.book", "action_view_overdue_loans",
                                                           [book_with_loans])),
        ("04-compute-not-assigned", lambda: admin.execute("library.book", "read", [book_without_loans],
                                                           ["is_available"])),
        ("05-zero-division-report", lambda: admin.get(
            f"/report/html/library_loans.report_book_stats/{book_without_loans}")),
        ("06-access-error", lambda: user.execute("library.loan", "action_charge_late_fee",
                                                  [loan_overdue_a])),
    ]


def server_log_since(since: str) -> str:
    result = subprocess.run(
        ["docker", "compose", "logs", "--no-color", "--no-log-prefix", "--since", since, "odoo"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    return result.stdout


def error_blocks(log: str) -> list[str]:
    """Split a server log into ERROR records with their traceback lines."""
    blocks, current = [], None
    for line in log.splitlines():
        if LOG_RECORD.match(line):
            if current:
                blocks.append("\n".join(current))
            current = [line] if " ERROR " in line else None
        elif current is not None:
            current.append(line)
    if current:
        blocks.append("\n".join(current))
    return blocks


def capture(bugs) -> int:
    since = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    failures = 0
    for name, trigger in bugs:
        folder = FIXTURES / name
        folder.mkdir(parents=True, exist_ok=True)
        try:
            result = trigger()
        except RpcError as exc:
            (folder / "traceback.txt").write_text(exc.debug.strip() + "\n", encoding="utf-8")
            print(f"[captured] {name}: {exc}")
            continue
        if isinstance(result, int) and result >= 500:
            print(f"[http {result}] {name}: traceback only in the server log")
            continue
        failures += 1
        print(f"[NOT REPRODUCED] {name}: returned {result!r}")

    log = server_log_since(since)
    CAPTURED.mkdir(parents=True, exist_ok=True)
    (CAPTURED / "demo-server.log").write_text(log, encoding="utf-8")
    blocks = error_blocks(log)
    report_blocks = [b for b in blocks if "ZeroDivisionError" in b]
    if report_blocks:
        (FIXTURES / "05-zero-division-report" / "log.txt").write_text(report_blocks[-1] + "\n", encoding="utf-8")
        print("[captured] 05-zero-division-report: log.txt from the server log")
    else:
        failures += 1
        print("[NOT FOUND] ZeroDivisionError in the server log")
    return failures


def verify(bugs) -> int:
    failures = 0
    for name, trigger in bugs:
        try:
            result = trigger()
        except RpcError as exc:
            failures += 1
            print(f"[STILL FAILS] {name}: {exc}")
            continue
        if isinstance(result, int) and result >= 400:
            failures += 1
            print(f"[STILL FAILS] {name}: HTTP {result}")
            continue
        print(f"[ok] {name}: {str(result)[:80]}")
    return failures


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("capture", "verify"):
        raise SystemExit(__doc__)
    db = os.environ.get("ODOO_DEMO_DB", "demo" if mode == "capture" else "demo_fixed")
    admin = Session(db, *ADMIN)
    user = Session(db, *USER)
    bugs = build_bugs(admin, user)
    failures = capture(bugs) if mode == "capture" else verify(bugs)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
