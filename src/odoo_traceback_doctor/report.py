"""Render a diagnosis (the dict from Diagnosis.to_dict) as Markdown for the terminal."""

from __future__ import annotations

LOCATED_FROM = {
    "frame": "traceback frame",
    "message": "error message (no frame in custom code)",
    "core_frame": "core frame (no custom code involved)",
}


def render_markdown(data: dict) -> str:
    error, confidence, location = data["error"], data["confidence"], data["location"]
    out = [
        "# Odoo error diagnosis",
        "",
        f"**{error['type'] or 'Error'}**: {_first_line(error['message'])}",
        "",
        f"- Category: `{error['category']}`: {error['title']}",
        f"- Confidence: **{confidence['level'].upper()}**: {confidence['reason']}",
    ]
    if error["chained_causes"]:
        out.append(f"- Raised while handling: {'; '.join(error['chained_causes'])}")

    out += ["", "## Where", ""]
    if location:
        member = " · ".join(p for p in (
            f"model `{location['model']}`" if location["model"] else "",
            f"class `{location['class_name']}`" if location["class_name"] else "",
            f"method `{location['method']}`" if location["method"] else "",
        ) if p)
        out += [
            f"- Module: `{location['module']}` ({location['module_kind']})",
            f"- File: `{location['file']}:{location['line']}`",
            f"- {member}" if member else "- Outside a model class",
            f"- Located from: {LOCATED_FROM.get(location['located_from'], location['located_from'])}",
            f"- Odoo version: {location['odoo_version'] or 'unknown'}",
            "",
            "```text",
            location["source"],
            "```",
        ]
    else:
        out.append("Not found in the configured addons.")

    out += ["", "## Probable cause (hints)", ""]
    out += [f"- {hint}" for hint in data["hints"]]
    out += [f"- Note: {note}" for note in data["notes"]]

    fix = data["fix"]
    if fix:
        out += ["", f"## Fix by inheritance: module `{fix['module_name']}`", ""]
        out.append("Draft only: edit the lines marked `# FIX` before installing. "
                   "The original module is not changed.")
        for path, content in fix["files"].items():
            if not content.strip():
                continue
            lang = "csv" if path.endswith(".csv") else "python"
            out += ["", f"`{fix['module_name']}/{path}`", "", f"```{lang}", content.rstrip(), "```"]
        if fix["notes"]:
            out += [""] + [f"- {note}" for note in fix["notes"]]

    out += ["", "## Call path (innermost last)", "", "| origin | module | file:line | function |",
            "|---|---|---|---|"]
    if data["frames_omitted"]:
        out.append(f"| … | | {data['frames_omitted']} outer frames omitted | |")
    for frame in data["frames"]:
        out.append(f"| {frame['origin']} | {frame['module'] or ''} | "
                   f"`{_short_path(frame['path'])}:{frame['line']}` | `{frame['function']}` |")
    return "\n".join(out) + "\n"


def _first_line(message: str) -> str:
    return message.strip().splitlines()[0] if message.strip() else ""


def _short_path(path: str) -> str:
    parts = path.replace("\\", "/").split("/")
    return "/".join(parts[-3:])
