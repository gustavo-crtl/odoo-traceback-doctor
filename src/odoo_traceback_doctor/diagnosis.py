"""One call from raw error text to a structured diagnosis (JSON-ready)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .addons_index import AddonsIndex
from .classifier import Classification, Confidence, assess_confidence, classify
from .fix_skeleton import FixSkeleton, build_fix_skeleton
from .locator import LocateResult, locate
from .traceback_parser import ParsedTraceback, parse_traceback

# Frames sent back to the client: the innermost ones are the useful part.
MAX_FRAMES_IN_OUTPUT = 12


@dataclass(frozen=True)
class Diagnosis:
    parsed: ParsedTraceback
    located: LocateResult
    classification: Classification
    confidence: Confidence
    fix: FixSkeleton | None

    def to_dict(self) -> dict:
        location = self.located.location
        frames = self.located.frames[-MAX_FRAMES_IN_OUTPUT:]
        return {
            "error": {
                "type": self.parsed.error_type,
                "message": self.parsed.message,
                "category": self.classification.category,
                "title": self.classification.title,
                "chained_causes": [f"{c.error_type}: {c.message}" for c in self.parsed.causes],
                "log_record": self.parsed.log_record,
                "input_truncated": self.parsed.truncated,
            },
            "location": asdict(location) if location else None,
            "frames": [
                {"path": f.frame.path, "line": f.frame.line, "function": f.frame.function,
                 "origin": f.origin, "module": f.module}
                for f in frames
            ],
            "frames_omitted": len(self.located.frames) - len(frames),
            "facts": self.classification.facts,
            "hints": list(self.classification.hints),
            "confidence": asdict(self.confidence),
            "notes": list(self.located.notes),
            "fix": asdict(self.fix) if self.fix else None,
        }


def diagnose(text: str, index: AddonsIndex, fix_module: str | None = None) -> Diagnosis:
    parsed = parse_traceback(text)
    located = locate(parsed, index)
    classification = classify(parsed, index, located.location)
    confidence = assess_confidence(located.location, classification)
    fix = build_fix_skeleton(located.location, classification, index, fix_module)
    return Diagnosis(parsed, located, classification, confidence, fix)
