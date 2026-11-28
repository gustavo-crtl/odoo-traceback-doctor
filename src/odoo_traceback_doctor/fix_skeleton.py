"""Draft a fix module that changes the located code by inheritance, never by editing it.

The result is text only: nothing is written to disk here.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass

from .addons_index import AddonsIndex, MethodDef, ModelClass
from .classifier import Classification
from .locator import Location

DEFAULT_VERSION = "18.0"
INDENT = "    "


@dataclass(frozen=True)
class FixSkeleton:
    module_name: str
    files: dict[str, str]  # path inside the fix module -> content
    notes: tuple[str, ...] = ()


def build_fix_skeleton(location: Location | None, classification: Classification, index: AddonsIndex,
                       fix_module: str | None = None) -> FixSkeleton | None:
    if location is None:
        return None
    name = fix_module or f"{location.module}_fix"
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", name):
        raise ValueError(f"Invalid module name '{name}': use lowercase letters, digits and underscores.")
    version = location.odoo_version or DEFAULT_VERSION
    if classification.fix_kind == "access_rights":
        return _access_rights_fix(name, version, location, classification, index)
    return _method_override_fix(name, version, location, classification, index)


# ---- method override -------------------------------------------------------------


def _method_override_fix(name: str, version: str, location: Location, classification: Classification,
                         index: AddonsIndex) -> FixSkeleton:
    module = index.modules[location.module]
    rel_path = location.file.split("/", 1)[1]
    model_class = _model_class(index, location)
    notes: list[str] = []
    if model_class is None or location.model is None:
        notes.append("The error line is not inside a model class: write the fix by hand.")
        body = f"{INDENT}pass"
        class_name, base, model = "ModelFix", "models.Model", location.model or "TODO.model"
    else:
        class_name, base, model = model_class.class_name, model_class.base, model_class.model
        method = model_class.methods.get(location.method or "")
        if method is None:
            notes.append("The error is outside a method (class body): no method to override.")
            body = f"{INDENT}pass"
        else:
            body = _method_source(index, module, rel_path, method, location.line, classification)
            notes.append(f"Full override of {method.name}: super() is not called, so the original code "
                         "does not run. Keep the same signature.")
            others = sorted({c.module for c, _ in index.find_method(model, method.name)} - {location.module})
            if others:
                notes.append(f"{method.name} is also defined in: {', '.join(others)}. Check the module load "
                             "order: a full override can skip their behavior.")
    if classification.fix_kind in ("data", "none"):
        notes.append("This kind of error is usually fixed in data or configuration, not in code.")

    imports = _imports(index, module, rel_path)
    py_name = f"models/{rel_path.rsplit('/', 1)[-1]}"
    python = "\n".join([
        *imports, "", "",
        f"class {class_name}({base}):",
        f'{INDENT}_inherit = "{model}"',
        "",
        body,
        "",
    ])
    files = {
        "__init__.py": "from . import models\n",
        "__manifest__.py": _manifest(name, version, location.module, [location.module], []),
        "models/__init__.py": f"from . import {py_name[len('models/'):-3]}\n",
        py_name: python,
    }
    return FixSkeleton(name, files, tuple(notes))


def _model_class(index: AddonsIndex, location: Location) -> ModelClass | None:
    module = index.modules[location.module]
    rel_path = location.file.split("/", 1)[1]
    for model_class in index.classes_in_file(module, rel_path):
        if model_class.class_name == location.class_name:
            return model_class
    return None


def _method_source(index: AddonsIndex, module, rel_path: str, method: MethodDef, error_line: int,
                   classification: Classification) -> str:
    """Original method source re-indented to class level, with a FIX marker at the error line."""
    numbered = index.read_lines(module, rel_path, method.start_line or method.line, method.end_line)
    base_indent = min((len(t) - len(t.lstrip()) for _, t in numbered if t.strip()), default=0)
    marker = f"# FIX ({classification.category}): {classification.title}"
    error_line = _offending_line(numbered, classification, method) or error_line
    in_body = method.line < error_line <= method.end_line
    out = [] if in_body else [INDENT + marker]
    for number, text in numbered:
        line = INDENT + text[base_indent:] if text.strip() else ""
        if in_body and number == error_line:
            out.append(" " * (len(line) - len(line.lstrip())) + marker)
        out.append(line.rstrip())
    return "\n".join(out)


def _offending_line(numbered: list[tuple[int, str]], classification: Classification,
                    method: MethodDef) -> int | None:
    """The traceback points at the start of a statement; the wrong name may be a few lines below."""
    facts = classification.facts
    if classification.category == "invalid_domain_field":
        pattern = re.compile(rf"""["']{re.escape(facts['field'])}["']""")
    elif classification.category == "missing_field":
        pattern = re.compile(rf"\.{re.escape(facts['attribute'])}\b")
    else:
        return None
    return next((n for n, text in numbered if n > method.line and pattern.search(text)), None)


def _imports(index: AddonsIndex, module, rel_path: str) -> list[str]:
    """Top-level imports of the original file, with relative imports made absolute."""
    text = "\n".join(t for _, t in index.read_lines(module, rel_path, 1, 10**7))
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ["from odoo import api, fields, models"]
    package = [module.name, *rel_path.split("/")[:-1]]
    lines = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level:
            parts = package[: len(package) - (node.level - 1)]
            target = ".".join(["odoo", "addons", *parts] + ([node.module] if node.module else []))
            node = ast.ImportFrom(module=target, names=node.names, level=0)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            lines.append(ast.unparse(node))
    return lines or ["from odoo import api, fields, models"]


# ---- access rights ---------------------------------------------------------------


def _access_rights_fix(name: str, version: str, location: Location, classification: Classification,
                       index: AddonsIndex) -> FixSkeleton:
    facts = classification.facts
    model, operation = facts["model"], facts["operation"]
    rules = index.access_rules(model)
    model_ref = rules[0].model_ref if rules else _model_ref(index, model)
    candidates = facts.get("candidate_groups") or []
    group = candidates[0] if candidates else "TODO_module.group_xmlid"
    notes = []
    if not candidates:
        notes.append("No group with read-only access was found: replace TODO_module.group_xmlid.")
    elif len(candidates) > 1:
        notes.append(f"Several candidate groups: {', '.join(candidates)}. The first one was used.")
    notes.append("Granting a right changes security for every user of that group: confirm it is intended. "
                 "If only this code path should bypass it, use sudo() in an override instead.")
    perms = {p: p in ("read", operation) for p in ("read", "write", "create", "unlink")}
    model_slug = model.replace(".", "_")
    group_slug = group.split(".")[-1]
    row_id = f"access_{model_slug}_{group_slug}_{operation}"
    csv = ("id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink\n"
           f"{row_id},{model} {group_slug} {operation},{model_ref},{group},"
           + ",".join("1" if perms[p] else "0" for p in ("read", "write", "create", "unlink")) + "\n")
    depends = sorted({ref.split(".")[0] for ref in (model_ref, group) if "." in ref and not ref.startswith("TODO")}
                     | {location.module})
    files = {
        "__init__.py": "",
        "__manifest__.py": _manifest(name, version, location.module, depends, ["security/ir.model.access.csv"]),
        "security/ir.model.access.csv": csv,
    }
    return FixSkeleton(name, files, tuple(notes))


def _model_ref(index: AddonsIndex, model: str) -> str:
    owners = [c.module for c in index.classes_for_model(model) if c.defines_model]
    return f"{owners[0] if owners else 'TODO_module'}.model_{model.replace('.', '_')}"


# ---- manifest ----------------------------------------------------------------------


def _manifest(name: str, version: str, target: str, depends: list[str], data: list[str]) -> str:
    def as_list(items):
        return "[" + ", ".join(f'"{i}"' for i in items) + "]"

    return (
        "{\n"
        f'    "name": "{target} - fixes",\n'
        f'    "version": "{version}.1.0.0",\n'
        f'    "summary": "Fixes by inheritance for {target}. Drafted by odoo-traceback-doctor.",\n'
        f'    "license": "LGPL-3",\n'
        f'    "depends": {as_list(depends)},\n'
        f'    "data": {as_list(data)},\n'
        '    "installable": True,\n'
        "}\n"
    )
