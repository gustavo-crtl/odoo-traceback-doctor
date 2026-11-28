"""Parse Python/Odoo tracebacks from raw text: a plain traceback, a server log or an RPC fault."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Tracebacks end with the error, so very large inputs keep their tail.
MAX_INPUT_CHARS = 200_000

TRACEBACK_HEADER = "Traceback (most recent call last):"
CHAIN_SEPARATORS = (
    "During handling of the above exception, another exception occurred:",
    "The above exception was the direct cause of the following exception:",
)
FRAME_RE = re.compile(r'^\s*File "(?P<path>[^"]+)", line (?P<line>\d+)(?:, in (?P<function>.+))?\s*$')
CARET_RE = re.compile(r"^\s*[\^~]+\s*$")
LOG_RECORD_RE = re.compile(
    r"^(?P<timestamp>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+) (?P<pid>\d+) (?P<level>[A-Z]+) "
    r"(?P<db>\S+) (?P<logger>[\w.]+): (?P<message>.*)$"
)
# "odoo-1  | " prefixes added by `docker compose logs`.
DOCKER_PREFIX_RE = re.compile(r"^[\w.-]+\s+\| ?")
EXCEPTION_RE = re.compile(r"^(?P<type>[A-Za-z_][\w.]*)(?::\s?(?P<message>.*))?$")
VERSION_RES = (
    re.compile(r"Odoo version (\d+\.\d)"),
    re.compile(r"[/\\]odoo-?(\d+\.0)[/\\]"),
)


class TracebackParseError(ValueError):
    """Raised when the text does not contain a Python traceback."""


@dataclass(frozen=True)
class Frame:
    path: str
    line: int
    function: str
    code: str = ""


@dataclass(frozen=True)
class ExceptionBlock:
    error_type: str
    message: str
    frames: tuple[Frame, ...]

    @property
    def short_type(self) -> str:
        """'odoo.exceptions.AccessError' -> 'AccessError'."""
        return self.error_type.rsplit(".", 1)[-1]


@dataclass(frozen=True)
class ParsedTraceback:
    error: ExceptionBlock
    causes: tuple[ExceptionBlock, ...] = ()  # earlier exceptions of the chain, oldest first
    log_record: dict | None = None
    odoo_version: str | None = None
    truncated: bool = False

    @property
    def error_type(self) -> str:
        return self.error.error_type

    @property
    def message(self) -> str:
        return self.error.message

    @property
    def frames(self) -> tuple[Frame, ...]:
        return self.error.frames


def parse_traceback(text: str) -> ParsedTraceback:
    """Parse the last traceback (with its chained causes) found in `text`."""
    truncated = len(text) > MAX_INPUT_CHARS
    if truncated:
        text = text[-MAX_INPUT_CHARS:]
    lines = _normalize(text)

    # endswith: in RPC faults the header follows "<Fault 1: '" on the same line.
    headers = [i for i, line in enumerate(lines) if line.rstrip().endswith(TRACEBACK_HEADER)]
    if not headers:
        raise TracebackParseError("No Python traceback found ('Traceback (most recent call last):').")

    blocks: list[tuple[ExceptionBlock, bool]] = []
    for position, start in enumerate(headers):
        end = headers[position + 1] if position + 1 < len(headers) else len(lines)
        blocks.append((_parse_block(lines, start, end), _is_chained(lines, start)))

    chain = [blocks[-1][0]]
    index = len(blocks) - 1
    while index > 0 and blocks[index][1]:
        index -= 1
        chain.insert(0, blocks[index][0])

    first_header = headers[index]
    return ParsedTraceback(
        error=chain[-1],
        causes=tuple(chain[:-1]),
        log_record=_last_log_record(lines[:first_header]),
        odoo_version=_detect_version(text),
        truncated=truncated,
    )


def _normalize(text: str) -> list[str]:
    # RPC faults printed with repr() keep "\n" as two characters.
    if TRACEBACK_HEADER + "\\n" in text and text.count("\\n") > text.count("\n"):
        text = text.replace("\\n", "\n").replace("\\'", "'").replace('\\"', '"')
        text = text.rstrip().removesuffix(">").rstrip().rstrip("'\"")  # closing "'>" of the repr
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    non_empty = [line for line in lines if line.strip()]
    prefixed = [line for line in non_empty if DOCKER_PREFIX_RE.match(line)]
    if non_empty and len(prefixed) * 2 >= len(non_empty):
        lines = [DOCKER_PREFIX_RE.sub("", line, count=1) for line in lines]
    return lines


def _is_chained(lines: list[str], header: int) -> bool:
    for line in reversed(lines[:header]):
        if line.strip():
            return line.strip() in CHAIN_SEPARATORS
    return False


def _parse_block(lines: list[str], start: int, end: int) -> ExceptionBlock:
    frames: list[Frame] = []
    i = start + 1
    while i < end:
        line = lines[i]
        match = FRAME_RE.match(line)
        if match:
            code = ""
            nxt = lines[i + 1] if i + 1 < end else ""
            if nxt[:1].isspace() and not FRAME_RE.match(nxt) and not CARET_RE.match(nxt):
                code = nxt.strip()
                i += 1
            frames.append(Frame(match["path"], int(match["line"]), (match["function"] or "").strip(), code))
        elif line.strip() and not line[:1].isspace():
            break  # first non-indented line: the exception itself
        i += 1  # carets, "[Previous line repeated ...]" and blank lines are skipped

    message_lines: list[str] = []
    while i < end:
        line = lines[i]
        if line.strip() in CHAIN_SEPARATORS or LOG_RECORD_RE.match(line):
            break
        message_lines.append(line.rstrip())
        i += 1
    while message_lines and not message_lines[-1].strip():
        message_lines.pop()

    if not message_lines:
        return ExceptionBlock("", "", tuple(frames))
    match = EXCEPTION_RE.match(message_lines[0])
    if not match:
        return ExceptionBlock("", "\n".join(message_lines), tuple(frames))
    message = "\n".join([match["message"] or "", *message_lines[1:]]).strip()
    return ExceptionBlock(match["type"], message, tuple(frames))


def _last_log_record(lines: list[str]) -> dict | None:
    for line in reversed(lines):
        match = LOG_RECORD_RE.match(line.strip())
        if match:
            return match.groupdict()
    return None


def _detect_version(text: str) -> str | None:
    for pattern in VERSION_RES:
        match = pattern.search(text)
        if match:
            return match.group(1)
    return None
