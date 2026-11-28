# Fixes drafted by odoo-traceback-doctor

`library_loans_doctor_fix` is the end-to-end check. It was built in two
commits, so you can compare what the tool produced with what was edited:

1. **Raw drafts:** the output of `odoo-doctor diagnose --format json --fix-module library_loans_doctor_fix`
   for the six bugs, merged into one module. Nothing edited.
2. **Completed:** only the lines marked `# FIX` were changed, as the AI client
   (Claude Code) does after reading the diagnosis.

Validation: install it in a fresh database and run the triggers.

```bash
docker compose run --rm odoo odoo -d demo_doctor -i library_loans_doctor_fix --stop-after-init
ODOO_DEMO_DB=demo_doctor python scripts/trigger_bugs.py verify
```
