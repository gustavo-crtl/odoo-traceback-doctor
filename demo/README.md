# Demo addon: `library_loans`

A small, fictitious library addon for Odoo 18 with six intentional bugs. It
produces real tracebacks for the tests and the demo GIF. All names, books and
people are invented.

`expected_fixes/library_loans_fix` contains the reference fix for each bug,
written by inheritance (`_inherit`) without touching `library_loans`.

| # | Bug | How it is triggered | Fix |
|---|-----|---------------------|-----|
| 01 | `AttributeError`: field `isbn13` does not exist | Confirm a draft loan | Override `action_confirm` |
| 02 | `Expected singleton` | Return several loans from the list view | Override `action_return` with a loop |
| 03 | Invalid field in a search domain | "Overdue Loans" button on a book | Override `action_view_overdue_loans` |
| 04 | `Compute method failed to assign` | Open a book that has no loans | Override `_compute_is_available` |
| 05 | `ZeroDivisionError` in a report | "Loan Statistics" report of a book with no returned loans | Override `_get_report_values` |
| 06 | `AccessError` creating a fine | Librarian (user `demo`) clicks "Charge Late Fee" | Access rule in the fix module |

## Run it

```bash
docker compose up -d db
docker compose run --rm odoo odoo -d demo -i library_loans --stop-after-init
docker compose run --rm odoo odoo -d demo_fixed -i library_loans_fix --stop-after-init
docker compose up -d odoo          # http://127.0.0.1:8070
```

- `demo`: buggy addon only. Log in as `admin`/`admin` or `demo`/`demo`.
- `demo_fixed`: buggy addon + reference fixes.
- `demo_doctor` (optional): buggy addon + the fixes drafted by the tool, see [`doctor_fixes/`](doctor_fixes/).

On Git Bash for Windows, prefix the `docker compose run` commands with
`MSYS_NO_PATHCONV=1`.

## Capture and verify

```bash
python scripts/trigger_bugs.py capture   # every bug must fail on "demo"
python scripts/trigger_bugs.py verify    # every call must succeed on "demo_fixed"
```

`capture` refreshes `tests/fixtures/bugs/<bug>/` with the real traceback.
`expected.json` in each folder is written by hand and states the location,
cause and fix that the diagnosis must find.

`verify` changes data in `demo_fixed`, for example loans become returned. To
start over, recreate that database.
