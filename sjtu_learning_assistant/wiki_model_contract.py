"""JSON-safe structural feedback for bounded Course Wiki model repair.

This module diagnoses a response; it never edits source text, approves content,
or substitutes for the strict Wiki validator and independent source review.
"""
from __future__ import annotations

import json
import re

MAX_RESPONSE_CHARS = 60_000
MAX_FEEDBACK_ISSUES = 200
_SOURCE_ID = re.compile(r"(?:S[0-9]{3,6}|[a-f0-9]{32,64})\Z")
_SHORT_ID = re.compile(r"S[0-9]{3,6}\Z")
_CITATION = re.compile(r"\[source:([^\]\n]+)\]")
_UNSAFE_BODY = re.compile(r"<[A-Za-z!/?][^>]*>|https?://|!\[", re.ASCII | re.IGNORECASE)
_UNSAFE_LABEL = re.compile(r"[\r\n\[\]<>]")


def has_unsafe_wiki_markup(body: str) -> bool:
    """Reject HTML-like tags, declarations, URLs and images, preserving math.

    An angle opened by a number, whitespace, minus sign or TeX backslash is
    mathematical text. Letter-opened tuples remain conservatively forbidden,
    alongside real HTML tags, comments and processing declarations.
    """
    return bool(_UNSAFE_BODY.search(body))


def _kind(value: object) -> str:
    return {dict: "object", list: "array", str: "string", int: "number",
            float: "number", bool: "boolean", type(None): "null"}.get(type(value), "other")


def _limits() -> dict:
    return {
        "concept_count": {"minimum": 1, "maximum": 20},
        "aliases_per_concept": {"maximum": 8},
        "relation_count": {"maximum": 30},
        "title_chars": {"minimum": 1, "maximum": 80},
        "overview_chars": {"minimum": 1, "maximum": 900},
        "concept_markdown_chars": {"minimum": 1, "maximum": 1400},
        "relation_reason_chars": {"minimum": 1, "maximum": 240},
        "response_chars": {"maximum": MAX_RESPONSE_CHARS},
    }


def extract_safe_validation_feedback(raw: object, allowed: set[str]) -> dict:
    """Return deterministic repair facts without echoing model prose or secrets.

    Only trusted source IDs of the short-reference or document-hash form are
    returned. Unknown short references can be identified exactly; arbitrary
    unknown values are reported by count and field position. Missing concept
    IDs mean absent from observed body citations, never editorial approval.
    """
    safe_allowed = {item for item in allowed
                    if type(item) is str and _SOURCE_ID.fullmatch(item)}
    result = {
        "json_status": "invalid_response_type",
        "limits": _limits(),
        "allowed_source_ids": sorted(safe_allowed),
        "invalid_allowed_source_count": len(allowed) - len(safe_allowed),
        "actual": {"concept_type": "null", "concept_count": None,
                   "covered_documents_type": "null", "covered_documents_count": None,
                   "concept_cited_source_count": 0,
                   "relation_type": "null", "relation_count": None},
        "missing_declared_source_ids": sorted(safe_allowed),
        "missing_concept_source_ids": sorted(safe_allowed),
        "unknown_source_ids": [],
        "unknown_source_count": 0,
        "coverage_assessable": False,
        "issues": [],
        "issue_count": 0,
        "issues_truncated": False,
    }

    def issue(field, code, **facts):
        result["issue_count"] += 1
        if len(result["issues"]) < MAX_FEEDBACK_ISSUES:
            result["issues"].append({"field": field, "code": code, **facts})
        else:
            result["issues_truncated"] = True

    if type(raw) is not str:
        issue("$", "type", actual_type=_kind(raw), expected_type="string")
        return result
    if len(raw) > MAX_RESPONSE_CHARS:
        result["json_status"] = "response_too_long"
        issue("$", "text_length", actual_chars=len(raw), maximum=MAX_RESPONSE_CHARS)
        return result
    value = raw.strip()
    if value.startswith("```json\n") and value.endswith("```"):
        value = value[8:-3].strip()
    try:
        candidate = json.loads(value)
    except (ValueError, RecursionError):
        result["json_status"] = "invalid_json"
        issue("$", "invalid_json")
        return result
    if type(candidate) is not dict:
        result["json_status"] = "invalid_root_type"
        issue("$", "type", actual_type=_kind(candidate), expected_type="object")
        return result

    result["json_status"] = "valid_object"
    unknown = set()
    coverage_assessable = True

    def text(value, field, maximum, label=False):
        if type(value) is not str:
            issue(field, "type", actual_type=_kind(value), expected_type="string")
            return False
        valid = True
        if not value.strip() or len(value) > maximum:
            issue(field, "text_length", actual_chars=len(value), minimum=1, maximum=maximum)
            valid = False
        if "\x00" in value or (label and _UNSAFE_LABEL.search(value.strip())):
            issue(field, "unsafe_format")
            valid = False
        return valid

    def unknown_ids(ids, field):
        unexpected = ids - safe_allowed
        if unexpected:
            unknown.update(unexpected)
            issue(field, "unknown_source", unknown_source_count=len(unexpected),
                  unknown_source_ids=sorted(item for item in unexpected if _SHORT_ID.fullmatch(item)))
        return unexpected

    def ids(value, field):
        nonlocal coverage_assessable
        if type(value) is not list:
            issue(field, "type", actual_type=_kind(value), expected_type="array")
            coverage_assessable = False
            return set()
        selected = set()
        for index, item in enumerate(value):
            if type(item) is not str:
                issue(f"{field}[{index}]", "type", actual_type=_kind(item), expected_type="string")
                coverage_assessable = False
            else:
                selected.add(item)
        if unknown_ids(selected, field):
            coverage_assessable = False
        return selected & safe_allowed

    def citations(value, field, maximum):
        nonlocal coverage_assessable
        valid = text(value, field, maximum)
        if type(value) is not str:
            coverage_assessable = False
            return set()
        selected = set(_CITATION.findall(value))
        if not selected:
            issue(field, "missing_citation")
            valid = False
        if unknown_ids(selected, field):
            valid = False
        if has_unsafe_wiki_markup(value):
            issue(field, "unsafe_format", instruction=(
                "Use plain parentheses or LaTeX for mathematical tuples; "
                "omit HTML, external links and remote images."))
            valid = False
        if not valid:
            coverage_assessable = False
        return selected & safe_allowed

    text(candidate.get("title"), "title", 80, label=True)
    citations(candidate.get("overview"), "overview", 900)
    declared = candidate.get("covered_documents")
    result["actual"]["covered_documents_type"] = _kind(declared)
    result["actual"]["covered_documents_count"] = len(declared) if type(declared) is list else None
    declared_ids = ids(declared, "covered_documents")
    result["missing_declared_source_ids"] = sorted(safe_allowed - declared_ids)
    if result["missing_declared_source_ids"]:
        issue("covered_documents", "coverage",
              missing_source_ids=result["missing_declared_source_ids"])

    concepts = candidate.get("concepts")
    result["actual"]["concept_type"] = _kind(concepts)
    result["actual"]["concept_count"] = len(concepts) if type(concepts) is list else None
    names, represented = set(), set()
    if type(concepts) is not list:
        issue("concepts", "type", actual_type=_kind(concepts), expected_type="array")
        coverage_assessable = False
    else:
        if not 1 <= len(concepts) <= 20:
            issue("concepts", "count_range", actual_count=len(concepts), minimum=1, maximum=20)
        for index, item in enumerate(concepts):
            prefix = f"concepts[{index}]"
            if type(item) is not dict:
                issue(prefix, "type", actual_type=_kind(item), expected_type="object")
                coverage_assessable = False
                continue
            name = item.get("name")
            if text(name, prefix + ".name", 80, label=True):
                name = name.strip()
                if name in names:
                    issue(prefix + ".name", "duplicate_concept")
                names.add(name)
            aliases = item.get("aliases")
            if type(aliases) is not list:
                issue(prefix + ".aliases", "type", actual_type=_kind(aliases), expected_type="array")
            else:
                if len(aliases) > 8:
                    issue(prefix + ".aliases", "count_range", actual_count=len(aliases), maximum=8)
                for alias_index, alias in enumerate(aliases):
                    text(alias, f"{prefix}.aliases[{alias_index}]", 80, label=True)
            cited = citations(item.get("markdown"), prefix + ".markdown", 1400)
            indexed = ids(item.get("source_ids"), prefix + ".source_ids")
            if indexed != cited:
                issue(prefix + ".source_ids", "source_index_mismatch",
                      index_only_source_ids=sorted(indexed - cited),
                      citation_only_source_ids=sorted(cited - indexed))
            represented.update(cited)
    result["actual"]["concept_cited_source_count"] = len(represented)
    result["missing_concept_source_ids"] = sorted(safe_allowed - represented)
    if result["missing_concept_source_ids"]:
        issue("concepts", "coverage", missing_source_ids=result["missing_concept_source_ids"])

    relations = candidate.get("relations")
    result["actual"]["relation_type"] = _kind(relations)
    result["actual"]["relation_count"] = len(relations) if type(relations) is list else None
    if type(relations) is not list:
        issue("relations", "type", actual_type=_kind(relations), expected_type="array")
    else:
        if len(relations) > 30:
            issue("relations", "count_range", actual_count=len(relations), maximum=30)
        for index, item in enumerate(relations):
            prefix = f"relations[{index}]"
            if type(item) is not dict:
                issue(prefix, "type", actual_type=_kind(item), expected_type="object")
                continue
            for endpoint in ("from", "to"):
                name = item.get(endpoint)
                if type(name) is not str:
                    issue(prefix + "." + endpoint, "type", actual_type=_kind(name), expected_type="string")
                elif name not in names:
                    issue(prefix + "." + endpoint, "unknown_concept")
            citations(item.get("reason"), prefix + ".reason", 240)

    result["unknown_source_ids"] = sorted(item for item in unknown if _SHORT_ID.fullmatch(item))
    result["unknown_source_count"] = len(unknown)
    result["coverage_assessable"] = coverage_assessable
    return result
