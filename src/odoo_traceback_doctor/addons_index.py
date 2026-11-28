"""Read-only index of Odoo addons source code.

Source files are parsed with `ast`; addon code is never imported or executed.
Only files inside the configured addons paths can be read.
"""

from __future__ import annotations

import ast
import csv
import io
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

MODULE_KINDS = ("core", "third_party", "custom")
MANIFEST_NAMES = ("__manifest__.py", "__openerp__.py")
SKIP_DIRS = frozenset({"tests", "migrations", "upgrades", "static", "i18n", "__pycache__"})
MAX_SOURCE_BYTES = 2_000_000
VERSION_RE = re.compile(r"^(\d+\.\d)\.\d+\.\d+")


class SourceAccessError(PermissionError):
    """Raised when a path points outside the configured addons paths."""


@dataclass(frozen=True)
class AddonsRoot:
    path: Path
    kind: str | None = None  # None: detect (core when it is an Odoo source tree, else custom)


@dataclass(frozen=True)
class Module:
    name: str
    path: Path
    kind: str
    manifest: dict

    @property
    def odoo_version(self) -> str | None:
        match = VERSION_RE.match(str(self.manifest.get("version", "")))
        return match.group(1) if match else None

    @property
    def depends(self) -> tuple[str, ...]:
        return tuple(self.manifest.get("depends", ()))


@dataclass(frozen=True)
class FieldDef:
    name: str
    field_type: str
    line: int
    compute: str | None = None
    related: str | None = None
    comodel: str | None = None


@dataclass(frozen=True)
class MethodDef:
    name: str
    line: int  # the "def" line, as shown in tracebacks
    end_line: int
    decorators: tuple[str, ...] = ()
    start_line: int = 0  # first decorator line (== line when there is none)


@dataclass(frozen=True)
class ModelClass:
    module: str
    rel_path: str  # path inside the module, posix style: "models/library_book.py"
    class_name: str
    line: int
    end_line: int
    model: str
    inherit: tuple[str, ...]
    defines_model: bool  # has its own _name (a new model, not only an extension)
    base: str = "models.Model"  # models.Model | models.AbstractModel | models.TransientModel
    fields: dict[str, FieldDef] = field(default_factory=dict)
    methods: dict[str, MethodDef] = field(default_factory=dict)

    @property
    def file(self) -> str:
        return f"{self.module}/{self.rel_path}"


@dataclass(frozen=True)
class AccessRule:
    module: str
    xmlid: str
    model_ref: str  # "module.model_x_y"
    group: str | None  # "module.group_x"; None = every user
    perms: dict[str, bool]


class AddonsIndex:
    def __init__(self, roots: Iterable[AddonsRoot]) -> None:
        self.roots = [AddonsRoot(Path(root.path).resolve(), root.kind) for root in roots]
        for root in self.roots:
            if root.kind is not None and root.kind not in MODULE_KINDS:
                raise ValueError(f"Unknown module kind '{root.kind}'. Use one of {MODULE_KINDS}.")
            if not root.path.is_dir():
                raise FileNotFoundError(f"Addons path not found: {root.path}")
        self.modules: dict[str, Module] = self._discover()
        self._class_cache: dict[Path, list[ModelClass]] = {}
        self._model_cache: dict[str, list[ModelClass]] = {}

    @classmethod
    def from_paths(cls, addons_path: str | Iterable[str], third_party: Iterable[str] = ()) -> AddonsIndex:
        """Build from an addons path string ("a,b" or os.pathsep separated) or a list of paths."""
        paths = _split_paths(addons_path) if isinstance(addons_path, str) else list(addons_path)
        third = {Path(p).resolve() for p in third_party}
        return cls(AddonsRoot(Path(p), "third_party" if Path(p).resolve() in third else None) for p in paths)

    # ---- discovery ------------------------------------------------------------

    def _discover(self) -> dict[str, Module]:
        modules: dict[str, Module] = {}
        for root in self.roots:
            kind = root.kind or ("core" if _is_odoo_source_tree(root.path) else "custom")
            for entry in sorted(root.path.iterdir()):
                manifest_path = next((entry / n for n in MANIFEST_NAMES if (entry / n).is_file()), None)
                if manifest_path is None or entry.name in modules:
                    continue  # like Odoo, the first addons path wins
                module_path = entry.resolve()
                if not module_path.is_relative_to(root.path):
                    continue  # symlink pointing outside the addons path
                manifest = _read_manifest(manifest_path)
                modules[entry.name] = Module(entry.name, module_path, kind, manifest)
        return modules

    # ---- lookups --------------------------------------------------------------

    def module_for_path(self, path: str) -> tuple[Module, str] | None:
        """Map a traceback path (any machine, any OS) to (module, path inside the module)."""
        parts = [p for p in re.split(r"[\\/]+", path) if p]
        for i, part in enumerate(parts[:-1]):
            module = self.modules.get(part)
            if module and (module.path.joinpath(*parts[i + 1:])).is_file():
                return module, "/".join(parts[i + 1:])
        return None

    def classes_in_file(self, module: Module, rel_path: str) -> list[ModelClass]:
        file_path = self._safe_path(module, rel_path)
        if file_path not in self._class_cache:
            self._class_cache[file_path] = _parse_classes(file_path, module.name, rel_path)
        return self._class_cache[file_path]

    def classes_for_model(self, model: str) -> list[ModelClass]:
        """Every class that defines or extends `model`, in addons path order."""
        if model in self._model_cache:
            return self._model_cache[model]
        # Cheap text filter first: only files that mention the model are parsed.
        needles = (f"'{model}'", f'"{model}"')
        found: list[ModelClass] = []
        for module in self.modules.values():
            for file_path in _python_files(module.path):
                text = _read_text(file_path)
                if text is None or not any(n in text for n in needles):
                    continue
                rel_path = file_path.relative_to(module.path).as_posix()
                found.extend(c for c in self.classes_in_file(module, rel_path) if c.model == model)
        self._model_cache[model] = found
        return found

    def find_field(self, model: str, field_name: str) -> list[tuple[ModelClass, FieldDef]]:
        return [(c, c.fields[field_name]) for c in self.classes_for_model(model) if field_name in c.fields]

    def find_method(self, model: str, method: str) -> list[tuple[ModelClass, MethodDef]]:
        return [(c, c.methods[method]) for c in self.classes_for_model(model) if method in c.methods]

    def access_rules(self, model: str) -> list[AccessRule]:
        """Rows of every ir.model.access.csv that target `model`."""
        suffix = "model_" + model.replace(".", "_")
        rules = []
        for module in self.modules.values():
            for csv_path in sorted(module.path.glob("security/*.csv")):
                if csv_path.name != "ir.model.access.csv":
                    continue
                text = _read_text(csv_path) or ""
                for row in csv.DictReader(io.StringIO(text)):
                    model_ref = (row.get("model_id:id") or "").strip()
                    if model_ref.split(".")[-1] != suffix:
                        continue
                    group = (row.get("group_id:id") or "").strip()
                    rules.append(AccessRule(
                        module=module.name,
                        xmlid=_qualify(module.name, (row.get("id") or "").strip()),
                        model_ref=_qualify(module.name, model_ref),
                        group=_qualify(module.name, group) if group else None,
                        perms={p: (row.get(f"perm_{p}") or "0").strip() == "1"
                               for p in ("read", "write", "create", "unlink")},
                    ))
        return rules

    def read_lines(self, module: Module, rel_path: str, start: int, end: int) -> list[tuple[int, str]]:
        """Return [(line number, text)] for start..end (1-based, inclusive)."""
        text = _read_text(self._safe_path(module, rel_path)) or ""
        lines = text.splitlines()
        start, end = max(1, start), min(len(lines), end)
        return [(n, lines[n - 1]) for n in range(start, end + 1)]

    def _safe_path(self, module: Module, rel_path: str) -> Path:
        candidate = (module.path / rel_path).resolve()
        if not candidate.is_relative_to(module.path):
            raise SourceAccessError(f"Path '{rel_path}' is outside module '{module.name}'.")
        if not candidate.is_file():
            raise FileNotFoundError(f"File not found: {module.name}/{rel_path}")
        return candidate


# ---- helpers -------------------------------------------------------------------


def _qualify(module: str, xmlid: str) -> str:
    return xmlid if "." in xmlid else f"{module}.{xmlid}"


def _split_paths(value: str) -> list[str]:
    separators = "," + (os.pathsep if os.pathsep != ":" else "")
    return [p.strip() for p in re.split(f"[{re.escape(separators)}]", value) if p.strip()]


def _is_odoo_source_tree(root: Path) -> bool:
    """odoo/addons inside the package, or addons/ next to odoo-bin."""
    parent = root.parent
    return (parent / "release.py").is_file() or (parent / "odoo-bin").is_file()


def _read_manifest(path: Path) -> dict:
    try:
        value = ast.literal_eval(path.read_text(encoding="utf-8"))
    except (ValueError, SyntaxError, UnicodeDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _python_files(module_path: Path) -> Iterable[Path]:
    for directory, subdirs, files in os.walk(module_path):
        subdirs[:] = sorted(d for d in subdirs if d not in SKIP_DIRS)
        for name in sorted(files):
            if name.endswith(".py"):
                yield Path(directory) / name


def _read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_SOURCE_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _parse_classes(path: Path, module: str, rel_path: str) -> list[ModelClass]:
    text = _read_text(path)
    if text is None:
        return []
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return []
    classes = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            model_class = _parse_class(node, module, rel_path)
            if model_class:
                classes.append(model_class)
    return classes


def _parse_class(node: ast.ClassDef, module: str, rel_path: str) -> ModelClass | None:
    name = inherit = None
    fields: dict[str, FieldDef] = {}
    methods: dict[str, MethodDef] = {}
    for stmt in node.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decorators = tuple(ast.unparse(d) for d in stmt.decorator_list)
            start = min([d.lineno for d in stmt.decorator_list] + [stmt.lineno])
            methods[stmt.name] = MethodDef(stmt.name, stmt.lineno, stmt.end_lineno or stmt.lineno,
                                           decorators, start)
            continue
        target, value = _assignment(stmt)
        if target == "_name":
            name = _literal(value)
        elif target == "_inherit":
            inherit = _literal(value)
        elif target:
            field_def = _field_def(target, value, stmt.lineno)
            if field_def:
                fields[target] = field_def
    if not isinstance(name, str):
        name = None
    if isinstance(inherit, str):
        inherit = (inherit,)
    inherit = tuple(i for i in (inherit or ()) if isinstance(i, str))
    model = name or (inherit[0] if inherit else None)
    if not model:
        return None
    return ModelClass(
        module=module, rel_path=rel_path, class_name=node.name, line=node.lineno,
        end_line=node.end_lineno or node.lineno, model=model, inherit=inherit,
        defines_model=bool(name) and name not in inherit,
        base=ast.unparse(node.bases[0]) if node.bases else "models.Model",
        fields=fields, methods=methods,
    )


def _assignment(stmt: ast.stmt) -> tuple[str | None, ast.expr | None]:
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        return stmt.targets[0].id, stmt.value
    if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value:
        return stmt.target.id, stmt.value
    return None, None


def _literal(value: ast.expr | None):
    try:
        return ast.literal_eval(value) if value is not None else None
    except ValueError:
        return None


def _field_def(name: str, value: ast.expr | None, line: int) -> FieldDef | None:
    """Recognize `name = fields.Type(...)`."""
    if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
            and isinstance(value.func.value, ast.Name) and value.func.value.id == "fields"):
        return None
    kwargs = {kw.arg: kw.value for kw in value.keywords if kw.arg}
    compute = kwargs.get("compute")
    if isinstance(compute, ast.Name):  # compute=_compute_x (function reference)
        compute_name = compute.id
    else:
        compute_name = _literal(compute) if compute is not None else None
    comodel = _literal(kwargs.get("comodel_name"))
    field_type = value.func.attr
    if comodel is None and field_type in ("Many2one", "One2many", "Many2many") and value.args:
        comodel = _literal(value.args[0])
    return FieldDef(
        name=name,
        field_type=field_type,
        line=line,
        compute=compute_name if isinstance(compute_name, str) else None,
        related=_str_or_none(_literal(kwargs.get("related"))),
        comodel=_str_or_none(comodel),
    )


def _str_or_none(value) -> str | None:
    return value if isinstance(value, str) else None
