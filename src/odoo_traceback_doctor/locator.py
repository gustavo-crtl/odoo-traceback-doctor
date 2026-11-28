"""Find where an Odoo error comes from: module, file, line, model, class and method."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .addons_index import AddonsIndex, MethodDef, ModelClass, Module
from .traceback_parser import Frame, ParsedTraceback

# Frames of modules the user can change come first; core is only a fallback.
EDITABLE_KINDS = ("custom", "third_party")
MAX_SOURCE_LINES = 60

COMPUTE_NOT_ASSIGNED_RE = re.compile(
    r"Compute method failed to assign (?P<model>[\w.]+)\([\d,\s]*\)\.(?P<field>\w+)"
)


@dataclass(frozen=True)
class FrameInfo:
    frame: Frame
    origin: str  # custom | third_party | core | framework | library | unknown
    module: str | None = None
    rel_path: str | None = None  # path inside the module


@dataclass(frozen=True)
class Location:
    module: str
    module_kind: str
    file: str  # "module/path/inside.py"
    line: int
    model: str | None
    class_name: str | None
    method: str | None
    located_from: str  # frame | message | core_frame
    odoo_version: str | None
    source: str  # numbered source of the method (or lines around `line`)
    frame_index: int | None = None


@dataclass(frozen=True)
class LocateResult:
    frames: tuple[FrameInfo, ...]
    location: Location | None
    notes: tuple[str, ...] = ()


def locate(parsed: ParsedTraceback, index: AddonsIndex) -> LocateResult:
    frames = tuple(classify_frame(frame, index) for frame in parsed.frames)
    notes: list[str] = []

    for position in range(len(frames) - 1, -1, -1):
        if frames[position].origin in EDITABLE_KINDS:
            return LocateResult(frames, _from_frame(frames[position], position, index, parsed, "frame"))

    from_message = _from_message(parsed, index)
    if from_message:
        notes.append("No frame in custom or third-party code; located from the error message.")
        return LocateResult(frames, from_message, tuple(notes))

    for position in range(len(frames) - 1, -1, -1):
        if frames[position].origin == "core" and frames[position].module:
            notes.append("Only core frames found: the cause is probably in the data or in the caller.")
            return LocateResult(frames, _from_frame(frames[position], position, index, parsed, "core_frame"),
                                tuple(notes))

    notes.append("Could not map any frame to the configured addons paths. Check ODOO_ADDONS_PATH.")
    return LocateResult(frames, None, tuple(notes))


def classify_frame(frame: Frame, index: AddonsIndex) -> FrameInfo:
    found = index.module_for_path(frame.path)
    if found:
        module, rel_path = found
        return FrameInfo(frame, module.kind, module.name, rel_path)
    return FrameInfo(frame, _origin_from_path(frame.path))


def _origin_from_path(path: str) -> str:
    """Guess the origin of a frame whose module is not indexed."""
    parts = [p for p in re.split(r"[\\/]+", path) if p]
    for i, part in enumerate(parts[:-1]):
        if part == "odoo":
            return "core" if parts[i + 1] == "addons" else "framework"
    if "enterprise" in parts:
        return "core"
    if "site-packages" in parts or "dist-packages" in parts or path.startswith("<"):
        return "library"
    return "unknown"


def _from_frame(info: FrameInfo, position: int, index: AddonsIndex, parsed: ParsedTraceback,
                located_from: str) -> Location:
    module = index.modules[info.module]
    line = info.frame.line
    model_class, method = _enclosing(index.classes_in_file(module, info.rel_path), line)
    return _location(index, module, info.rel_path, line, model_class, method, located_from, parsed, position)


def _from_message(parsed: ParsedTraceback, index: AddonsIndex) -> Location | None:
    match = COMPUTE_NOT_ASSIGNED_RE.search(parsed.message)
    if not match:
        return None
    model, field_name = match["model"], match["field"]
    computes = [f.compute for _, f in index.find_field(model, field_name) if f.compute]
    if not computes:
        return None
    candidates = index.find_method(model, computes[-1])
    if not candidates:
        return None
    # Prefer the override the user can change; the last one in load order runs.
    editable = [c for c in candidates if index.modules[c[0].module].kind in EDITABLE_KINDS]
    model_class, method = (editable or candidates)[-1]
    module = index.modules[model_class.module]
    return _location(index, module, model_class.rel_path, method.line, model_class, method,
                     "message", parsed, None)


def _enclosing(classes: list[ModelClass], line: int) -> tuple[ModelClass | None, MethodDef | None]:
    for model_class in classes:
        if model_class.line <= line <= model_class.end_line:
            for method in model_class.methods.values():
                if method.line <= line <= method.end_line:
                    return model_class, method
            return model_class, None
    return None, None


def _location(index: AddonsIndex, module: Module, rel_path: str, line: int,
              model_class: ModelClass | None, method: MethodDef | None, located_from: str,
              parsed: ParsedTraceback, position: int | None) -> Location:
    if method:
        start = method.start_line or method.line
        end = min(method.end_line, start + MAX_SOURCE_LINES - 1)
    else:
        start, end = line - 5, line + 5
    numbered = index.read_lines(module, rel_path, start, end)
    source = "\n".join(f"{'>' if n == line else ' '} {n:4d} | {text}" for n, text in numbered)
    return Location(
        module=module.name,
        module_kind=module.kind,
        file=f"{module.name}/{rel_path}",
        line=line,
        model=model_class.model if model_class else None,
        class_name=model_class.class_name if model_class else None,
        method=method.name if method else None,
        located_from=located_from,
        odoo_version=parsed.odoo_version or module.odoo_version,
        source=source,
        frame_index=position,
    )
