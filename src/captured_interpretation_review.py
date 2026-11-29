"""Bounded individual source-meaning review over the existing fallback contract.

Only a freshly authorized rebuilt assessment may reach this pure adapter. Actor
fields are caller-supplied server metadata, not authentication or source truth.
No specialist evaluator, complete-bundle confirmation or governed decision is
introduced. Historical native JSON records never serialize executable state.
"""
from dataclasses import asdict, replace
from datetime import date, datetime
import json
import re

from src.control_assurance import (
    ControlReviewState, Observation, inspect_control, observation_fingerprint, record_control_review,
)
from src.evidence_source_validation import _digest, reuse_evidence_bindings
from src.focused_followup import (
    GENERATOR_VERSION, _evaluation, _exercise_ambiguity, _tls_endpoint,
)
from src.upload_assessment import UploadAssessment
from src.upload_evaluation import VERSION as EXTRACTOR_VERSION


HELPER_VERSION = "M7-captured-meaning-1"
MAX_RECORDS = 16
MAX_RECORD_BYTES = 8192
_RECORD_FIELDS = frozenset(("schema_version", "helper_version", "record_index", "requirement_id",
    "bundle_fingerprint", "control_bundle_fingerprint", "candidate", "context", "action", "decision",
    "confirms_meaning", "rationale", "actor", "recorded_at", "record_fingerprint"))
_OBSERVATION_FIELDS = tuple(Observation.__dataclass_fields__)
_CANDIDATE_FIELDS = frozenset((*_OBSERVATION_FIELDS, "fact_fingerprint", "document_id", "filename", "content_sha256"))
_CONTEXT_FIELDS = frozenset(("customer_policy_id", "policy_version", "threshold", "service", "environment",
    "as_of", "uncertainties", "blocking_reasons"))
_FAMILIES = ("ENC-01", "BCP-01")


def _text(value, limit, *, empty=False, multiline=False):
    if (type(value) is not str or len(value) > limit or not empty and not value.strip()
            or value != value.strip()
            or any((ord(c) < 32 and not (multiline and c in "\n\t")) or ord(c) == 127 for c in value)):
        raise ValueError("Invalid bounded interpretation-review text.")


def _hex(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Invalid interpretation-review fingerprint.")


def _stamp(value):
    _text(value, 64)
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("Interpretation-review time requires a timezone.")
    return stamp


def _keys(value, expected):
    if type(value) is not dict or set(value) != set(expected):
        raise ValueError("Unsupported interpretation-review fields.")


def _actor(actor):
    _keys(actor, ("issuer", "subject", "role"))
    for key, limit in (("issuer", 500), ("subject", 255), ("role", 80)):
        _text(actor[key], limit)


def _context(context):
    _keys(context, _CONTEXT_FIELDS)
    for key, limit in (("customer_policy_id", 500), ("policy_version", 120), ("threshold", 4096),
                       ("service", 500), ("environment", 500)):
        _text(context[key], limit)
    _text(context["as_of"], 10)
    if date.fromisoformat(context["as_of"]).isoformat() != context["as_of"]:
        raise ValueError("Invalid interpretation-review assessment date.")
    for key in ("uncertainties", "blocking_reasons"):
        values = context[key]
        if type(values) is not list or len(values) > 32:
            raise ValueError("Interpretation-review context exceeds its bound.")
        for value in values:
            _text(value, 1200)


def _candidate(candidate):
    _keys(candidate, _CANDIDATE_FIELDS)
    for key, limit in (("fact_id", 160), ("dimension", 80), ("source_id", 160), ("location", 512),
            ("quote", 2048), ("subject", 2048), ("concern", 80), ("document_id", 80), ("filename", 120)):
        _text(candidate[key], limit, empty=key == "concern", multiline=key == "quote")
    value = candidate["value"]
    if type(value) not in (bool, int, str, type(None)):
        raise ValueError("Unsupported interpretation value.")
    if type(value) is str:
        _text(value, 2048, empty=True)
    if type(value) is int and not -(2**63) <= value < 2**63:
        raise ValueError("Interpretation value exceeds its integer bound.")
    if candidate["active"] is not None and type(candidate["active"]) is not bool:
        raise ValueError("Invalid interpretation activation.")
    for key in ("source_fingerprint", "fact_fingerprint", "content_sha256"):
        _hex(candidate[key])
    observation = Observation(**{key: candidate[key] for key in _OBSERVATION_FIELDS})
    if observation_fingerprint(observation) != candidate["fact_fingerprint"]:
        raise ValueError("Interpretation snapshot fingerprint differs.")


def validate_interpretation(record):
    """Validate detached native history, including inert historical helper versions."""
    _keys(record, _RECORD_FIELDS)
    if type(record["schema_version"]) is not int or record["schema_version"] != 1:
        raise ValueError("Unsupported interpretation-review schema.")
    _text(record["helper_version"], 80)
    if type(record["record_index"]) is not int or not 0 <= record["record_index"] < MAX_RECORDS:
        raise ValueError("Invalid interpretation-review ordinal.")
    if record["requirement_id"] not in _FAMILIES:
        raise ValueError("Interpretation review is limited to the tested TLS/DR families.")
    for key in ("bundle_fingerprint", "control_bundle_fingerprint", "record_fingerprint"):
        _hex(record[key])
    _candidate(record["candidate"])
    _context(record["context"])
    _actor(record["actor"])
    _stamp(record["recorded_at"])
    _text(record["rationale"], 1200, multiline=True)
    if type(record["confirms_meaning"]) is not bool:
        raise ValueError("Meaning confirmation must be explicit.")
    if record["decision"] == "supported":
        if record["action"] not in ("meaning", "exception") or record["confirms_meaning"] is not True:
            raise ValueError("Supported meaning requires its separate explicit action.")
    elif record["decision"] in ("unsupported", "ambiguous"):
        if record["action"] != "challenge" or record["confirms_meaning"] is not False:
            raise ValueError("Challenge one unsupported or ambiguous interpretation.")
    else:
        raise ValueError("Unsupported interpretation-review decision.")
    encoded = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    if len(encoded) > MAX_RECORD_BYTES or record["record_fingerprint"] != _digest(
            {key: value for key, value in record.items() if key != "record_fingerprint"}):
        raise ValueError("Interpretation-review record is oversized or its fingerprint differs.")
    return json.loads(encoded)


def _records(records):
    if type(records) not in (list, tuple) or len(records) > MAX_RECORDS:
        raise ValueError("Use bounded native interpretation history.")
    result = [validate_interpretation(record) for record in records]
    if (any(record["record_index"] != index for index, record in enumerate(result))
            or len({record["record_fingerprint"] for record in result}) != len(result)):
        raise ValueError("Interpretation-review ordinals cannot be reordered or replayed.")
    return result


def _material(model, requirement_id):
    if type(model) is not UploadAssessment or requirement_id not in _FAMILIES:
        return None
    rows = [row for row in model.worklist.rows if row.requirement_id == requirement_id]
    mappings = [mapping for mapping in model.scenario.requirements if mapping.requirement.requirement_id == requirement_id]
    links = [link for link in model.scenario.assurance_links if link.case.requirement.requirement_id == requirement_id]
    if len(rows) != 1 or len(mappings) != 1 or len(links) != 1 or rows[0].review is None:
        return None
    row, mapping, case = rows[0], mappings[0], links[0].case
    if case.evaluator is not None:
        raise ValueError("Captured meaning review must retain the fallback assurance boundary.")
    evaluation = _evaluation(model, row, mapping)
    extracted = {fact["fact_id"]: fact for fact in evaluation["facts"]}
    if set(extracted) != {proposal.fact_id for proposal in case.proposals}:
        raise ValueError("Rebuilt interpretation candidates differ.")
    exercise = _exercise_ambiguity(row, [fact for fact in evaluation["facts"] if fact["eligible_for_preview"]]) if requirement_id == "BCP-01" else []
    ambiguous_exercises = {item["source_fingerprint"] for item in exercise}
    guards, proposals = {}, []
    for proposal in case.proposals:
        fact = extracted[proposal.fact_id]
        if asdict(proposal) != {key: fact[key] for key in _OBSERVATION_FIELDS}:
            raise ValueError("The displayed and native interpretation candidates differ.")
        guard = []
        if requirement_id == "ENC-01":
            endpoint = _tls_endpoint(fact)
            if endpoint is None:
                guard.append("Endpoint identity or postposed scope is ambiguous; do not confirm a normalized listener/port meaning.")
            else:
                proposal = replace(proposal, subject=endpoint)
        elif proposal.source_fingerprint in ambiguous_exercises:
            guard.append("Multiple exercise identities share this original; completion and metrics are not bound to one exercise.")
        guards[proposal.fact_id] = guard
        proposals.append(proposal)
    case = replace(case, proposals=tuple(proposals), evaluator=None)
    with reuse_evidence_bindings(model.documents + model.context_documents):
        base = inspect_control(case)
    owners = {bound.fingerprint: bound for bound in base.evidence}
    items = {}
    for fact in base.facts:
        proposal, raw = fact.proposal, extracted[fact.proposal.fact_id]
        owner = owners.get(proposal.source_fingerprint)
        if owner is None or raw["document_id"] != owner.source.document_id:
            raise ValueError("An interpretation lacks an exact original source.")
        snapshot = {**asdict(proposal), "fact_fingerprint": fact.fingerprint,
            "document_id": owner.source.document_id, "filename": owner.document.filename,
            "content_sha256": owner.content_sha256}
        blocks = list(dict.fromkeys([*fact.reasons, *guards[proposal.fact_id]]))
        if raw["eligible_for_preview"] is not True:
            blocks.append("Extractor eligibility is unresolved; declarations and a matching quotation do not verify technical meaning.")
        context = {"customer_policy_id": case.requirement.customer_policy_id, "policy_version": case.requirement.policy_version,
            "threshold": case.threshold_summary, "service": case.requirement.service,
            "environment": case.requirement.environment, "as_of": case.as_of.isoformat(),
            "uncertainties": list(dict.fromkeys(raw["uncertainties"])), "blocking_reasons": blocks}
        items[proposal.fact_id] = {"candidate": snapshot, "context": context, "direction": fact.direction,
            "eligible": raw["eligible_for_preview"] is True and not blocks and not context["uncertainties"]}
    # This digest contains only native unreviewed material. It never includes the
    # review overlay or reasons introduced by a previous analyst challenge.
    bundle = _digest({"helper": HELPER_VERSION, "extractor": EXTRACTOR_VERSION, "scope_guards": GENERATOR_VERSION,
        "assessment_scope": asdict(model.worklist.scope),
        "control_bundle": base.bundle_fingerprint, "items": items})
    return {"case": case, "base": base, "items": items, "bundle": bundle}


def _compatible(material, record):
    return (record["helper_version"] == HELPER_VERSION and record["bundle_fingerprint"] == material["bundle"]
            and record["control_bundle_fingerprint"] == material["base"].bundle_fingerprint)


def _current_tail(material, records):
    relevant = [record for record in records if record["requirement_id"] == material["case"].requirement.requirement_id]
    tail = []
    for record in reversed(relevant):
        if not _compatible(material, record):
            break
        tail.append(record)
    return list(reversed(tail))


def _replay(model, material, records):
    # A -> B -> A is a new review context after B was explicitly judged. Replay
    # only the contiguous current tail; old A meanings must not silently revive.
    tail = _current_tail(material, records)
    state, latest = ControlReviewState(), {}
    with reuse_evidence_bindings(model.documents + model.context_documents):
        for record in tail:
            fact_id = record["candidate"]["fact_id"]
            item = material["items"].get(fact_id)
            if item is None or record["candidate"] != item["candidate"] or record["context"] != item["context"]:
                raise ValueError("A compatible review does not match its exact source/context snapshot.")
            if record["decision"] == "supported" and not item["eligible"]:
                raise ValueError("An ineligible interpretation cannot acquire meaning confirmation.")
            state = record_control_review(material["case"], state, action=record["action"],
                expected_bundle=material["base"].bundle_fingerprint,
                analyst=record["actor"]["issuer"] + " / " + record["actor"]["subject"],
                reviewed_on=_stamp(record["recorded_at"]).date(), rationale=record["rationale"],
                fact_ids=(fact_id,), presented_fingerprints=(item["candidate"]["fact_fingerprint"],),
                confirms=record["confirms_meaning"], decision=record["decision"])
            latest[fact_id] = record
        view = inspect_control(material["case"], state)
    return state, view, latest


def interpretation_view(model, records=(), requirement_id=None):
    """Flat current candidates, with individual meaning distinct from assurance."""
    history = _records(records)
    result = []
    for rid in _FAMILIES if requirement_id is None else (requirement_id,):
        material = _material(model, rid)
        if material is None:
            continue
        _, reviewed, current = _replay(model, material, history)
        native = {fact.proposal.fact_id: fact for fact in reviewed.facts}
        for fact_id, item in material["items"].items():
            record = current.get(fact_id)
            status = ("Unreviewed" if record is None else
                "Challenged " + record["decision"] if record["action"] == "challenge" else
                "Confirmed adverse meaning" if record["action"] == "exception" else "Confirmed meaning")
            blocking = list(dict.fromkeys([*item["context"]["blocking_reasons"], *item["context"]["uncertainties"],
                                          *native[fact_id].reasons]))
            result.append({**item["candidate"], **item["context"], "requirement_id": rid,
                "helper_version": HELPER_VERSION, "bundle_fingerprint": material["bundle"],
                "control_bundle_fingerprint": material["base"].bundle_fingerprint,
                "direction": item["direction"], "adverse": item["direction"] == "adverse",
                "eligible_for_confirmation": item["eligible"], "confirmation_allowed": item["eligible"] and not blocking,
                "blocking_reasons": blocking, "status": status,
                "current_review_fingerprint": record["record_fingerprint"] if record else None,
                "semantic_confirmation_only": True, "governed_decision": False})
    return result


def record_interpretation(model, records, requirement_id, *, bundle_fingerprint, fact_id, fact_fingerprint,
                          decision, rationale, confirms_meaning, actor, recorded_at):
    history = _records(records)
    if len(history) >= MAX_RECORDS:
        raise ValueError("Interpretation-review history is full.")
    _actor(actor)
    _stamp(recorded_at)
    _text(rationale, 1200, multiline=True)
    material = _material(model, requirement_id)
    if material is None or bundle_fingerprint != material["bundle"]:
        raise ValueError("The interpretation/source/policy bundle changed; inspect it again.")
    item = material["items"].get(fact_id)
    if item is None or fact_fingerprint != item["candidate"]["fact_fingerprint"]:
        raise ValueError("The selected interpretation changed; inspect it again.")
    if decision == "supported":
        if confirms_meaning is not True or not item["eligible"]:
            raise ValueError("Explicit confirmation of an eligible individual meaning is required.")
        action = "exception" if item["direction"] == "adverse" else "meaning"
    elif decision in ("unsupported", "ambiguous"):
        if confirms_meaning is not False:
            raise ValueError("A challenge cannot confirm meaning.")
        action = "challenge"
    else:
        raise ValueError("Choose a supported, unsupported or ambiguous individual meaning.")
    record = {"schema_version": 1, "helper_version": HELPER_VERSION, "record_index": len(history),
        "requirement_id": requirement_id, "bundle_fingerprint": material["bundle"],
        "control_bundle_fingerprint": material["base"].bundle_fingerprint,
        "candidate": item["candidate"], "context": item["context"], "action": action, "decision": decision,
        "confirms_meaning": confirms_meaning, "rationale": rationale, "actor": actor, "recorded_at": recorded_at}
    record["record_fingerprint"] = _digest(record)
    record = validate_interpretation(record)
    # Replaying the contiguous native context tail retains blocking challenges;
    # resetting a state here would silently permit reconfirmation after challenge.
    _replay(model, material, [*history, record])
    return record


def interpretation_history(model, records):
    history = _records(records)
    current, active_indices = {}, {}
    for rid in _FAMILIES:
        material = _material(model, rid)
        if material is not None:
            _, _, current[rid] = _replay(model, material, history)
            active_indices[rid] = {record["record_index"] for record in _current_tail(material, history)}
    result = []
    for record in history:
        rid = record["requirement_id"]
        current_record = current.get(rid, {}).get(record["candidate"]["fact_id"])
        if current_record == record:
            status = "Current"
        elif record["record_index"] in active_indices.get(rid, set()):
            status = "Superseded"
        else:
            status = "Stale context"
        result.append(dict(record, status=status, semantic_confirmation_only=True, governed_decision=False))
    return result


def apply_review_overlay(model, records):
    """Include a compact requirement ledger without altering source candidates."""
    history = interpretation_history(model, records)
    if not history:
        return model
    entries = []
    for rid in sorted({record["requirement_id"] for record in history}):
        relevant = [record for record in history if record["requirement_id"] == rid]
        entries.append({"requirement_id": rid, "review_fingerprint": _digest([
                {"record_index": record["record_index"], "record_fingerprint": record["record_fingerprint"],
                 "status": record["status"]} for record in relevant]),
            "challenged_fact_ids": sorted({record["candidate"]["fact_id"] for record in relevant
                if record["status"] == "Current" and record["decision"] in ("unsupported", "ambiguous")})})
    return replace(model, customer_context={**model.customer_context, "interpretation_reviews": entries})
