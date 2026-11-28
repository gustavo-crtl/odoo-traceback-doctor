"""Copy the Odoo core Python sources out of the demo container, for indexing.

Usage:
    python scripts/fetch_odoo_source.py            # -> .odoo-src/18.0/odoo/...

Then use .odoo-src/18.0/odoo/addons as the first entry of ODOO_ADDONS_PATH.
Only *.py files are copied (the full addons folder is >1 GB of static assets).
Standard library only.
"""

from __future__ import annotations

import io
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_PARENT = "/usr/lib/python3/dist-packages"
FIND_AND_TAR = (
    f"cd {PACKAGE_PARENT} && "
    "python3 -c 'import odoo.release as r; print(r.series)' >&2 && "
    "find odoo -name '*.py' -print0 | tar --null -T - -cf -"
)


def main() -> None:
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "odoo", "sh", "-c", FIND_AND_TAR],
        cwd=ROOT, capture_output=True, check=False,
    )
    if result.returncode != 0:
        sys.exit(f"docker compose exec failed:\n{result.stderr.decode(errors='replace')}")
    series = result.stderr.decode().strip().splitlines()[-1]
    target = ROOT / ".odoo-src" / series
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
        # "data" filter blocks absolute paths, ".." and links outside the target.
        archive.extractall(target, filter="data")
    count = sum(1 for _ in (target / "odoo").rglob("*.py"))
    print(f"Odoo {series}: {count} Python files in {target / 'odoo'}")
    print(f"Core addons path: {target / 'odoo' / 'addons'}")


if __name__ == "__main__":
    main()
