"""Tool logic shared by the CLI and the MCP server. Independent of MCP so it can be tested."""

from __future__ import annotations

from collections.abc import Callable

from .addons_index import AddonsIndex
from .config import Settings
from .diagnosis import diagnose

MAX_SOURCE_LINES = 200
MAX_MEMBERS = 80  # fields/methods listed per class in find_model


class DoctorService:
    def __init__(self, settings: Settings, index_factory: Callable[[], AddonsIndex] | None = None) -> None:
        self._settings = settings
        # A fresh index per call: fixes applied on disk are never hidden by a stale cache.
        self._index_factory = index_factory or settings.build_index

    def analyze_traceback(self, text: str, fix_module: str | None = None) -> dict:
        if not text or not text.strip():
            raise ValueError("Paste the traceback or the server log of the error.")
        return diagnose(text, self._index_factory(), fix_module).to_dict()

    def find_model(self, model: str) -> dict:
        index = self._index_factory()
        classes = index.classes_for_model(model)
        if not classes:
            raise LookupError(f"Model '{model}' was not found in the configured addons.")
        return {
            "model": model,
            "classes": [
                {
                    "module": c.module,
                    "module_kind": index.modules[c.module].kind,
                    "file": c.file,
                    "line": c.line,
                    "class_name": c.class_name,
                    "base": c.base,
                    "defines_model": c.defines_model,
                    "inherit": list(c.inherit),
                    "fields": {n: f.field_type for n, f in list(c.fields.items())[:MAX_MEMBERS]},
                    "methods": {n: m.line for n, m in list(c.methods.items())[:MAX_MEMBERS]},
                }
                for c in classes
            ],
            "access_rules": [
                {"module": r.module, "group": r.group, **r.perms} for r in index.access_rules(model)
            ],
        }

    def read_source(self, file: str, start: int = 1, end: int | None = None) -> dict:
        """Read lines of `module/path/inside.py` from the configured addons (read-only)."""
        module_name, _, rel_path = file.replace("\\", "/").partition("/")
        index = self._index_factory()
        module = index.modules.get(module_name)
        if module is None or not rel_path:
            raise LookupError(f"'{file}' is not a file of a configured module. Use 'module/path/file.py'.")
        start = max(1, start)
        end = min(end or start + MAX_SOURCE_LINES - 1, start + MAX_SOURCE_LINES - 1)
        lines = index.read_lines(module, rel_path, start, end)
        return {
            "file": f"{module_name}/{rel_path}",
            "module_kind": module.kind,
            "start": start,
            "end": lines[-1][0] if lines else start,
            "source": "\n".join(f"{n:5d} | {text}" for n, text in lines),
        }
