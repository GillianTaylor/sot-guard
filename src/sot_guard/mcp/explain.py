"""Factual explanations for finding codes — static metadata, never an LLM.

The brief is explicit: ``explain_finding`` explains from rule metadata, deterministically. This
module is that metadata: a fixed table keyed on :class:`FindingCode`, so the same code always
yields the same explanation, run after run.
"""

from __future__ import annotations

from sot_guard.core.models import FindingCode

_EXPLANATIONS: dict[str, dict[str, str]] = {
    FindingCode.FORMAT_MISMATCH: {
        "meaning": "A field's value does not match the required pattern (naming convention).",
        "typical_cause": "A hostname or identifier was created or renamed off-convention.",
        "how_to_fix": "Rename the object to satisfy the rule's regex, or adjust the rule if the "
        "convention itself changed.",
    },
    FindingCode.MISSING_FIELD: {
        "meaning": "A required field is absent or empty.",
        "typical_cause": "Documentation debt — the object was created without the field, or a "
        "regex check found the audited field missing.",
        "how_to_fix": "Populate the field on the object in the Source of Truth.",
    },
    FindingCode.MISSING_TAGS: {
        "meaning": "The object is missing one or more required tags.",
        "typical_cause": "Ownership/environment tagging was skipped when the object was created.",
        "how_to_fix": "Add the listed tags to the object.",
    },
    FindingCode.DUPLICATE_VALUE: {
        "meaning": "Two or more in-scope objects share a value that must be unique.",
        "typical_cause": "A duplicated IP, serial or asset tag — often a copy/paste or an import.",
        "how_to_fix": "Find the objects sharing the value and correct or remove the duplicate.",
    },
    FindingCode.OUT_OF_RANGE: {
        "meaning": "A numeric field sits outside its allowed range (or is not a number).",
        "typical_cause": "A rack position, VLAN id or similar value was entered incorrectly.",
        "how_to_fix": "Correct the value so it falls within the rule's min/max bounds.",
    },
    FindingCode.AGGREGATE_OUT_OF_RANGE: {
        "meaning": "The count of related objects is outside the expected range "
        "(e.g. too few redundant uplinks).",
        "typical_cause": "Missing cabling/interfaces/sessions, or related objects undocumented.",
        "how_to_fix": "Provision or document the missing related objects until the count is "
        "back in range.",
    },
    FindingCode.ATTRIBUTE_INCOHERENCE: {
        "meaning": "A value encoded in one field contradicts the object's real attribute "
        "(e.g. the site in a name differs from the object's actual site).",
        "typical_cause": "A typo in the name, or a device moved without being renamed.",
        "how_to_fix": "Fix whichever is wrong — the name or the attribute — so the two agree. "
        "This catches errors a format check cannot, because the value still matches the pattern.",
    },
    FindingCode.REFERENCE_INCOHERENCE: {
        "meaning": "A field disagrees with the same field on a referenced object "
        "(e.g. a device sits in a rack that belongs to a different site).",
        "typical_cause": "An object was moved or re-parented without updating its own attributes.",
        "how_to_fix": "Align the object with the referenced object, or correct the reference.",
    },
    FindingCode.CUSTOM: {
        "meaning": "A custom (user-provided) check reported a violation.",
        "typical_cause": "Depends on the custom rule; see its description.",
        "how_to_fix": "Refer to the rule's own description and remediation guidance.",
    },
}


def explain_code(code: str) -> dict[str, str]:
    """Return the factual explanation for a finding code (safe for unknown codes)."""
    entry = _EXPLANATIONS.get(code)
    if entry is None:
        return {"code": code, "meaning": "Unknown finding code."}
    return {"code": code, **entry}
