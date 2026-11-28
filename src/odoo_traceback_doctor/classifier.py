"""Rules for common Odoo errors: category, extracted facts and hints for the probable cause.

The rules only state facts that can be checked in the traceback and in the source.
Explaining the cause in context is left to the AI client.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from .addons_index import AddonsIndex
from .locator import Location
from .traceback_parser import ParsedTraceback

MODEL_NAME = r"[a-z_][\w]*(?:\.[\w]+)+"
# Verbs used in Odoo's AccessError message -> ir.model.access permission.
ACCESS_VERBS = {"access": "read", "read": "read", "modify": "write", "write": "write",
                "create": "create", "delete": "unlink", "unlink": "unlink"}


@dataclass(frozen=True)
class Classification:
    category: str
    title: str
    fix_kind: str  # method_override | access_rights | data | none | unknown
    facts: dict = field(default_factory=dict)
    hints: tuple[str, ...] = ()


@dataclass(frozen=True)
class Confidence:
    level: str  # high | medium | low
    reason: str


@dataclass(frozen=True)
class _Rule:
    category: str
    error_types: tuple[str, ...]  # short exception names; empty = any
    pattern: re.Pattern
    build: Callable[[re.Match, AddonsIndex, Location | None], Classification]


def classify(parsed: ParsedTraceback, index: AddonsIndex, location: Location | None) -> Classification:
    short_type = parsed.error.short_type
    for rule in RULES:
        if rule.error_types and short_type not in rule.error_types:
            continue
        match = rule.pattern.search(parsed.message)
        if match:
            return rule.build(match, index, location)
    return Classification(
        category="unknown",
        title=f"{short_type or 'Error'} not covered by the built-in rules",
        fix_kind="unknown",
        hints=("Read the located method and the frames above it to find the cause.",),
    )


def assess_confidence(location: Location | None, classification: Classification) -> Confidence:
    known = classification.category != "unknown"
    if location is None:
        return Confidence("low", "The error could not be mapped to the configured addons.")
    if location.located_from in ("frame", "message") and known:
        how = "a traceback frame" if location.located_from == "frame" else "the error message"
        return Confidence("high", f"Located from {how} and matched the '{classification.category}' rule.")
    if location.located_from in ("frame", "message"):
        return Confidence("medium", "Located in the source, but no built-in rule matched the error.")
    if known:
        return Confidence("medium", "Rule matched, but only core frames were found: check the caller and the data.")
    return Confidence("low", "Only core frames and no matching rule.")


# ---- rule builders -------------------------------------------------------------


def _similar(index: AddonsIndex, model: str, name: str) -> list[str]:
    members: set[str] = set()
    for model_class in index.classes_for_model(model):
        members.update(model_class.fields)
        members.update(model_class.methods)
    return difflib.get_close_matches(name, sorted(members), n=3, cutoff=0.6)


def _field_exists(index: AddonsIndex, model: str, name: str) -> bool:
    return bool(index.find_field(model, name) or index.find_method(model, name))


def _missing_field(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    model, attribute = match["model"], match["attr"]
    similar = _similar(index, model, attribute)
    hints = [f"'{attribute}' is not a field or method of {model} in the indexed addons."]
    if similar:
        hints.append(f"Similar names on {model}: {', '.join(similar)}.")
    hints.append("If the field comes from another module, add that module to 'depends'.")
    return Classification("missing_field", f"{model} has no attribute '{attribute}'", "method_override",
                          {"model": model, "attribute": attribute, "similar": similar}, tuple(hints))


def _expected_singleton(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    model = match["model"]
    ids = [int(i) for i in re.findall(r"\d+", match["ids"])]
    method = location.method if location else None
    hints = [
        f"Code that expects one record received {len(ids)} records of {model}.",
        "Loop over the recordset (for record in self) or call self.ensure_one() if only one is allowed.",
    ]
    if method and method.startswith("action_"):
        hints.append(f"{method} is a button/server-action method: it can be called on several records from a list view.")
    return Classification("expected_singleton", f"Expected singleton on {model}", "method_override",
                          {"model": model, "record_ids": ids, "record_count": len(ids)}, tuple(hints))


def _invalid_domain_field(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    model = match["model"] or match["model2"]
    name = match["field"] or match["field2"]
    similar = _similar(index, model, name)
    hints = [f"The domain uses '{name}', which is not a field of {model}."]
    if similar:
        hints.append(f"Similar names on {model}: {', '.join(similar)}.")
    return Classification("invalid_domain_field", f"Invalid field '{name}' in a domain on {model}",
                          "method_override", {"model": model, "field": name, "similar": similar,
                                              "leaf": match["leaf"]}, tuple(hints))


def _compute_not_assigned(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    model, name = match["model"], match["field"]
    computes = sorted({f.compute for _, f in index.find_field(model, name) if f.compute})
    hints = [
        f"The compute method of {model}.{name} returned without assigning a value to some records.",
        "Assign the field in every branch, for every record (an else branch or a default before the if).",
    ]
    return Classification("compute_not_assigned", f"Compute of {model}.{name} did not assign a value",
                          "method_override", {"model": model, "field": name, "compute_methods": computes},
                          tuple(hints))


def _zero_division(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    hints = ["A divisor is zero for some records (empty recordset, zero quantity or amount)."]
    if location and location.method == "_get_report_values":
        hints.append("Report code runs for every selected record: guard the division for records without data.")
    return Classification("zero_division", "Division by zero", "method_override", {}, tuple(hints))


def _access_error(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    operation = ACCESS_VERBS.get(match["operation"], match["operation"])
    model = match["model"]
    groups =re.findall(r"^\s*- (.+)$", match.string, flags=re.MULTILINE)
    rules = index.access_rules(model)
    allowed = sorted({r.group or "(everyone)" for r in rules if r.perms.get(operation)})
    # Groups that can already read but not do `operation` are the usual candidates.
    candidates = sorted({r.group for r in rules if r.group and r.perms.get("read") and not r.perms.get(operation)}
                        - set(allowed))
    hints = [f"The user's groups do not grant '{operation}' on {model} (ir.model.access)."]
    if candidates:
        hints.append(f"Groups with read but no {operation} access: {', '.join(candidates)}.")
    hints.append("Fix by granting the right in a new module (ir.model.access.csv), or, if only this code path "
                 "should bypass it, use sudo() deliberately and document why.")
    return Classification("access_error", f"No '{operation}' access on {model}", "access_rights",
                          {"model": model, "operation": operation, "allowed_groups_message": groups,
                           "groups_with_access": allowed, "candidate_groups": candidates}, tuple(hints))


def _record_rule(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    return Classification("record_rule", "Blocked by a record rule (ir.rule)", "data", {},
                          ("A record rule hides or protects these records for the current user/company.",
                           "Check multi-company fields and ir.rule domains before changing code."))


def _missing_record(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    return Classification("missing_record", "Record does not exist or was deleted", "method_override", {},
                          ("The code keeps an id of a record that was deleted (or never committed).",
                           "Use record.exists() before reading it, or fix what deletes it."))


def _model_not_found(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    model = match["model"]
    defined_in = sorted({c.module for c in index.classes_for_model(model) if c.defines_model})
    hints = [f"The registry has no model {model}: the module that defines it is not installed or not in 'depends'."]
    if defined_in:
        hints.append(f"{model} is defined in: {', '.join(defined_in)}.")
    return Classification("model_not_found", f"Model {model} not in the registry", "data",
                          {"model": model, "defined_in": defined_in}, tuple(hints))


def _signature_mismatch(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    return Classification("signature_mismatch", "Method called with the wrong arguments", "method_override", {},
                          ("An override probably changed the method signature or forgot *args/**kwargs.",
                           "Compare the override with the original method and keep the same parameters."))


def _db_constraint(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    return Classification("database_constraint", "Database constraint violated", "data",
                          {"detail": match.group(0)},
                          ("The values written violate a NOT NULL, UNIQUE or foreign key constraint.",
                           "Check required fields, defaults and _sql_constraints of the model."))


def _business_error(match: re.Match, index: AddonsIndex, location: Location | None) -> Classification:
    return Classification("business_rule", "Error raised on purpose by a business rule", "none", {},
                          ("UserError/ValidationError are raised by code to block an operation.",
                           "Usually the data must change, not the code. Read the condition before the raise."))


RULES = (
    _Rule("missing_field", ("AttributeError",),
          re.compile(rf"'(?P<model>{MODEL_NAME})' object has no attribute '(?P<attr>\w+)'"), _missing_field),
    _Rule("expected_singleton", ("ValueError",),
          re.compile(rf"Expected singleton: (?P<model>{MODEL_NAME})\((?P<ids>[^)]*)\)"), _expected_singleton),
    _Rule("invalid_domain_field", ("ValueError",),
          re.compile(rf"Invalid field (?:(?P<model>{MODEL_NAME})\.(?P<field>\w+)(?: in leaf (?P<leaf>.+))?"
                     rf"|'(?P<field2>\w+)' on model '(?P<model2>{MODEL_NAME})')"), _invalid_domain_field),
    _Rule("compute_not_assigned", ("ValueError",),
          re.compile(rf"Compute method failed to assign (?P<model>{MODEL_NAME})\([\d,\s]*\)\.(?P<field>\w+)"),
          _compute_not_assigned),
    _Rule("zero_division", ("ZeroDivisionError",), re.compile(r".*", re.DOTALL), _zero_division),
    _Rule("access_error", ("AccessError",),
          re.compile(rf"not allowed to (?P<operation>{'|'.join(ACCESS_VERBS)}) .*?\((?P<model>{MODEL_NAME})\)"),
          _access_error),
    _Rule("record_rule", ("AccessError",), re.compile(r"security restrictions|record rule|top-secret", re.I),
          _record_rule),
    _Rule("missing_record", ("MissingError",), re.compile(r".*", re.DOTALL), _missing_record),
    _Rule("model_not_found", ("KeyError",), re.compile(rf"^'(?P<model>{MODEL_NAME})'$"), _model_not_found),
    _Rule("signature_mismatch", ("TypeError",),
          re.compile(r"takes \d+ positional|missing \d+ required|unexpected keyword argument"), _signature_mismatch),
    _Rule("database_constraint", ("NotNullViolation", "UniqueViolation", "ForeignKeyViolation", "IntegrityError"),
          re.compile(r".+"), _db_constraint),
    _Rule("business_rule", ("UserError", "ValidationError"), re.compile(r".*", re.DOTALL), _business_error),
)
