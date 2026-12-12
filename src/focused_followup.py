"""One source-bound TLS/DR question proposal; never factual confirmation.

The caller supplies a freshly authorized rebuilt assessment. This pure adapter
authenticates nobody, changes no model, and sends no message. Existing typed
candidate extraction and explicit insufficiency review remain the boundaries.
"""
from dataclasses import replace
from datetime import datetime
import json
import re
from types import SimpleNamespace

from src.dr_assurance import DrThreshold
from src.evidence_source_validation import _digest, segment_id
from src.guided_assessment_demo import active_actions, record_action, row_fingerprint
from src.organization_methodology import OrganizationMethodology
from src.tls_assurance import TlsThreshold
from src.upload_assessment import UploadAssessment, record_upload_review
from src.upload_evaluation import (ADJACENT_DURATION_LIMITATION, _explicit_tls_port_observation,
    adverse_review_priority, evaluate_uploads, source_kind_review_candidates)


GENERATOR_VERSION = "M7-focused-followup-7"
_FIELDS = frozenset(("schema_version", "generator_version", "request_fingerprint",
    "requirement_id", "question", "dimensions", "row_fingerprint", "action_recorded_at",
    "draft_fingerprint", "action_index"))
_LIMITATION = ("Question proposal from unconfirmed source candidates. An analyst must review the full originals "
    "and confirm insufficiency; no supplied dimension is verified, no complete scope is inferred, "
    "and no control, risk or vendor decision is made.")


def _text(value, limit):
    if (type(value) is not str or not 1 <= len(value) <= limit or value != value.strip()
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError("Use bounded plain follow-up text.")


def _hex(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Invalid follow-up fingerprint.")


def _timestamp(value):
    _text(value, 64)
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("Follow-up action time requires a timezone.")


def _evaluation(model, row, mapping):
    # Reuse actual bound originals and the existing extractor, not a browser's
    # preview or a copied hypothetical outcome. This does not reparse files.
    context = model.customer_context
    policy = None
    if "methodology_snapshot" in context:
        policy = OrganizationMethodology.from_dict(context["methodology_snapshot"])
        if (policy.fingerprint != context.get("methodology_sha256")
                or policy.definition["organization_id"] != mapping.requirement.customer_policy_id
                or policy.definition["version"] != mapping.requirement.policy_version):
            raise ValueError("Follow-up policy differs from the captured requirement.")
    intake = SimpleNamespace(service=mapping.requirement.service,
        environment=mapping.requirement.environment, as_of=model.worklist.scope.as_of,
        methodology=policy)
    _, _, evaluation = evaluate_uploads(intake, tuple(row.review.evidence),
        row.requirement_id, mapping.threshold)
    return evaluation


def _citations(row, evaluation, extra=()):
    originals = {segment_id(bound.source.document_id, ordinal): (bound, segment)
                 for bound in row.review.evidence
                 for ordinal, segment in enumerate(bound.document.segments, 1)}
    retained, seen = [], set()
    # Candidate exceptions come first so a bounded summary cannot hide their
    # cited basis behind benign context. Full originals remain in the report.
    # Keep the leading eligible exception's source basis inside the citation cap,
    # ahead of untyped adverse claims. Preserve all other relative priorities.
    candidates = sorted([*extra, *evaluation['facts']], key=lambda f: (
        f.get('direction') != 'adverse',
        not (f.get('direction') == 'adverse' and f.get('eligible_for_preview') is True)))
    for item in [*candidates, *(c for source in evaluation["sources"] for c in source["context_citations"])]:
        found = originals.get(item["source_id"])
        if found is None:
            continue
        bound, segment = found
        if (item["source_fingerprint"] != bound.fingerprint or item["location"] != segment.location
                or not item["quote"] or item["quote"] not in segment.text):
            continue
        key = (item["source_id"], item["quote"])
        if key in seen:
            continue
        seen.add(key)
        citation = {"document_id": bound.source.document_id, "source_id": item["source_id"],
            "source_fingerprint": bound.fingerprint, "filename": bound.document.filename,
            "location": segment.location, "quote": item["quote"], "confirmed": False,
            "service": bound.source.service, "environment": bound.source.environment,
            "observed_on": bound.source.observed_on.isoformat() if bound.source.observed_on else None}
        retained.append((item, citation))
    if len(retained) <= 32:
        return [citation for _, citation in retained], 0
    # Represent distinct sources, dimensions and opposing accounts before a
    # repeated statement can consume the cap. Keep the leading eligible adverse
    # candidate first, and retain distinct endpoints/values before repetitions.
    representatives, distinct, repeated = [], [], []
    groups, meanings = set(), set()
    for item, citation in retained:
        group = (citation['document_id'], item.get('dimension', item.get('field', 'source_context')),
                 item.get('direction'), item.get('eligible_for_preview'))
        meaning = (group, item.get('subject'), json.dumps(item.get('value', item['quote']), sort_keys=True))
        if group not in groups:
            representatives.append(citation)
        elif meaning not in meanings:
            distinct.append(citation)
        else:
            repeated.append(citation)
        groups.add(group)
        meanings.add(meaning)
    result = [*representatives, *distinct, *repeated]
    return result[:32], max(0, len(result) - 32)


def _exercise_ambiguity(row, facts):
    """Explicit multiple record identities block same-original metric binding.

    A document can contain several exercises. Recognizing bounded headings is
    only an abstention guard; absence of a heading never verifies one exercise.
    """
    candidates = {fact["document_id"] for fact in facts}
    ambiguous = []
    for bound in row.review.evidence:
        if bound.source.document_id not in candidates:
            continue
        labels = {}
        for ordinal, segment in enumerate(bound.document.segments, 1):
            for raw in segment.text.splitlines():
                line = raw.strip().lstrip("#* ")
                match = re.fullmatch(r"(?:(?:DR|recovery)\s+)?(?:exercise|test)(?:\s+(?:id|identifier|name))?"
                    r"(?:\s*[:#=-]\s*|\s+)([A-Za-z0-9][A-Za-z0-9_. -]{0,119})[:.]?", line, re.I)
                if match is None:
                    continue
                label = match.group(1).strip().rstrip(".").casefold()
                if label.split()[0] in {"date", "results", "result", "report", "record", "completed", "not",
                        "scope", "exclusions", "evidence", "was", "is", "has", "had"}:
                    continue
                labels[label] = {"source_id": segment_id(bound.source.document_id, ordinal),
                    "source_fingerprint": bound.fingerprint, "location": segment.location, "quote": raw.strip()}
        if len(labels) > 1:
            ambiguous.extend(list(labels.values())[:4])
    return ambiguous


def _tls_endpoint(fact):
    """Keep explicit endpoint qualifiers from the exact source quotation.

    The underlying historical extractor intentionally retains a shorter subject.
    Its port alone cannot identify an endpoint across configuration and scans.
    Multiple qualified identities in the full quoted line require clarification;
    a clause cannot borrow another clause's endpoint or protocol statements.
    """
    port = _explicit_tls_port_observation(fact["quote"].strip())
    if port is not None and port[0] == fact["subject"]:
        words = port[0].split()
        if (sum(word in ("primary", "alternate") for word in words) > 1
                or sum(word in ("production", "test", "staging", "development", "sandbox") for word in words) > 1):
            return None
        return port[0]  # The strict full-quote grammar already retains qualifiers.
    protocol = re.search(r"\bTLS\s*v?\s*1\.[0-3]\b", fact["quote"], re.I)
    if protocol and re.search(r"\b(?:on|in)\b", fact["quote"][protocol.end():], re.I):
        # The state parser accepts postposed listener/endpoint and environment
        # scopes. Their relationship to the earlier subject is unverified.
        # Abstain for every such tail instead of normalizing those identities.
        return None
    identities = set()
    for match in re.finditer(r"\b((?:(?:primary|alternate|production|test|staging|development|sandbox)\s+){0,2})"
            r"(listener|endpoint)\s+([a-z0-9][a-z0-9_.:/-]*)", fact["quote"], re.I):
        modifiers = match.group(1).casefold().split()
        roles = [word for word in modifiers if word in ("primary", "alternate")]
        environments = [word for word in modifiers if word not in ("primary", "alternate")]
        if len(roles) > 1 or len(environments) > 1:
            return None
        bare = match.group(2).casefold() + " " + match.group(3).rstrip(":,.")
        identities.add((bare, " ".join([*roles, *environments, bare])))
    if len(identities) != 1:
        return None
    bare, qualified = next(iter(identities))
    return qualified if bare == fact["subject"] else None


def _tls_binding_question():
    return (["endpoint_binding"], "Identify the exact endpoint for each cited protocol statement and bind "
        "its configuration and dated protocol test to that same endpoint, preserving primary/alternate "
        "and environment qualifications; a shared port or ambiguous quoted line cannot establish this match.")


def _tls_conflict_identity_ambiguous(facts):
    identities = {}
    for fact in facts:
        identities.setdefault(fact["subject"], set()).add(_tls_endpoint(fact))
    return any(None in qualified or len(qualified) > 1 for qualified in identities.values())


def _tls_question(facts, threshold):
    qualified = [(fact, _tls_endpoint(fact)) for fact in facts]
    if any(endpoint is None for _, endpoint in qualified):
        return _tls_binding_question()
    adverse = [f for f in facts if f["direction"] == "adverse"]
    minimum = f"TLS {threshold.minimum_version // 10}.{threshold.minimum_version % 10}"
    if adverse:
        subjects = sorted({endpoint for fact, endpoint in qualified if fact["direction"] == "adverse"})
        subject = subjects[0] if len(subjects) == 1 and len(subjects[0]) <= 160 else "the cited endpoints"
        return (["enabled_version"], f"Reconcile the cited below-policy activation on {subject} against the customer "
            f"minimum {minimum}; provide that endpoint's current configuration and dated protocol test, "
            "including corrective evidence or an explanation of the exception.")
    groups = {}
    for fact, endpoint in qualified:
        groups.setdefault((endpoint, fact["source_kind"]), []).append(fact)
    subjects = sorted({subject for subject, _ in groups})
    if not subjects:
        return (["configuration", "operating_test", "endpoint_scope"],
            f"Provide the assessed endpoint inventory with current enabled-minimum {minimum} configuration "
            "and dated protocol-rejection tests for the in-scope production and alternate endpoints.")
    missing_config, missing_test, missing_rejection = [], [], []
    for subject in subjects:
        for kind, missing in (("configuration", missing_config), ("test", missing_test)):
            rows = groups.get((subject, kind), [])
            if not rows:
                missing.append(subject)
                continue
            disabled = {f["value"] for f in rows if f["dimension"] == "disabled_version"}
            allowed = any(f["dimension"] == "enabled_version" and type(f["value"]) is int
                          and f["value"] >= threshold.minimum_version for f in rows)
            if not allowed or not set(range(10, threshold.minimum_version)) <= disabled:
                missing_rejection.append((subject, kind))
    dimensions, clauses = [], []
    def labels(values):
        joined = ", ".join(sorted(set(values)))
        return joined if len(joined) <= 180 else "the cited endpoints"
    if missing_config:
        dimensions.append("configuration")
        clauses.append(f"current enabled-minimum {minimum} configuration for {labels(missing_config)}")
    if missing_test:
        dimensions.append("operating_test")
        clauses.append(f"dated protocol tests for {labels(missing_test)}")
    if missing_rejection:
        dimensions.append("protocol_rejection")
        clauses.append(f"the remaining below-minimum protocol-rejection/allowed-minimum details for {labels(s for s, _ in missing_rejection)} "
                       "in the cited configuration or test records")
    dimensions.append("endpoint_scope")
    if clauses:
        return dimensions, ("Provide " + "; ".join(clauses) + ", with an endpoint inventory identifying the "
            "production/alternate endpoints those records cover. Retain the already supplied protocol statements.")
    return dimensions, ("Provide the assessed endpoint inventory and identify any production or alternate endpoints "
        "absent from the supplied configuration and scans, with records for those remaining endpoints; "
        "the supplied endpoint protocol statements are retained for analyst review.")


def _dr_question(facts, threshold):
    adverse = [f for f in facts if f["direction"] == "adverse"]
    if adverse:
        dimensions = list(dict.fromkeys(f["dimension"] for f in adverse))
        issues = []
        if "achieved_rto_minutes" in dimensions:
            issues.append(f"achieved RTO above the customer limit of {threshold.max_rto_minutes} minutes")
        if "achieved_rpo_minutes" in dimensions:
            issues.append(f"achieved RPO above the customer limit of {threshold.max_rpo_minutes} minutes")
        if "scope_complete" in dimensions:
            issues.append("excluded or untested service dependencies")
        if "completed" in dimensions:
            issues.append("an incomplete recovery exercise")
        return dimensions, ("Reconcile the cited candidate " + "; ".join(issues) +
            f"; provide corrective dated exercise evidence for the affected objectives/dependencies within "
            f"the customer's {threshold.max_test_age_days}-day interval, or explain the exception.")
    required = ["completed"]
    if threshold.max_rto_minutes is not None:
        required.append("achieved_rto_minutes")
    if threshold.max_rpo_minutes is not None:
        required.append("achieved_rpo_minutes")
    groups = {}
    for fact in facts:
        if fact["dimension"] in required and (fact["dimension"] != "completed" or fact["value"] is True):
            groups.setdefault(fact["document_id"], set()).add(fact["dimension"])
    if not groups:
        objectives = []
        if threshold.max_rto_minutes is not None:
            objectives.append(f"achieved RTO against {threshold.max_rto_minutes} minutes")
        if threshold.max_rpo_minutes is not None:
            objectives.append(f"achieved RPO against {threshold.max_rpo_minutes} minutes")
        metrics = ", including " + " and ".join(objectives) if objectives else ""
        return [*required, "scope_complete"], (f"Provide one completed full-service recovery exercise record dated "
            f"within {threshold.max_test_age_days} days{metrics}, and its tested dependencies/exclusions; "
            "policy targets do not supply operating results.")
    best = max(sorted(groups), key=lambda key: len(groups[key]))
    missing = [dimension for dimension in required if dimension not in groups[best]]
    if missing:
        labels = {"completed": "completion evidence",
                  "achieved_rto_minutes": f"achieved RTO against the customer limit of {threshold.max_rto_minutes} minutes",
                  "achieved_rpo_minutes": f"achieved RPO against the customer limit of {threshold.max_rpo_minutes} minutes"}
        return [*missing, "exercise_binding"], ("Provide " + " and ".join(labels[d] for d in missing) +
            " tied to the same dated exercise as the supplied recovery results, with its service/dependency scope; "
            "do not combine metrics from different exercises.")
    return ["scope_complete"], ("Provide the tested service/dependency inventory and exclusions for the same dated "
        "completed exercise as the supplied recovery results; the existing exercise statements remain available "
        "for analyst confirmation.")


def _dr_conflicts_need_date_binding(evaluation):
    """Different dated supporting metrics alone do not establish a contradiction."""
    conflicts = evaluation["preview"]["conflicts"]
    if not conflicts or any(check["dimension"] not in
            ("achieved_rto_minutes", "achieved_rpo_minutes") for check in conflicts):
        return False
    facts = {fact["fact_id"]: fact for fact in evaluation["facts"]}
    if any(fact["eligible_for_preview"] and fact["direction"] == "adverse" for fact in facts.values()):
        return False
    dates = {source["document_id"]: source["extracted"]["date"] for source in evaluation["sources"]}
    for check in conflicts:
        rows = [facts.get(fact_id) for fact_id in check["fact_ids"]]
        if not rows or any(row is None or not row["eligible_for_preview"]
                           or row["direction"] != "support" for row in rows):
            return False
        documents = {row["document_id"] for row in rows}
        if any(len({row["value"] for row in rows if row["document_id"] == document_id}) > 1
               for document_id in documents):
            return False
        observed = {dates.get(document_id) for document_id in documents}
        if len(documents) < 2 or None in observed or len(observed) != len(documents):
            return False
    return True


def draft_followup(model, requirement_id):
    """Propose one narrow question from source candidates; mutate nothing."""
    if type(model) is not UploadAssessment or requirement_id not in ("ENC-01", "BCP-01"):
        return None
    rows = [row for row in model.worklist.rows if row.requirement_id == requirement_id]
    mappings = [mapping for mapping in model.scenario.requirements
                if mapping.requirement.requirement_id == requirement_id]
    if len(rows) != 1 or len(mappings) != 1 or rows[0].review is None:
        return None
    row, mapping = rows[0], mappings[0]
    if type(mapping.threshold) is not (TlsThreshold if requirement_id == "ENC-01" else DrThreshold):
        return None
    evaluation = _evaluation(model, row, mapping)
    kinds = {source["document_id"]: source["extracted"]["kind"] for source in evaluation["sources"]}
    facts = [dict(fact, source_kind=kinds[fact["document_id"]]) for fact in evaluation["facts"]
             if fact["eligible_for_preview"] and fact["confirmed"] is False]
    uncertainties = list(dict.fromkeys([_LIMITATION,
        *(issue for source in evaluation["sources"] for issue in source["uncertainties"]),
        *(issue for fact in evaluation["facts"] for issue in fact["uncertainties"])]))
    exercise_ambiguity = _exercise_ambiguity(row, facts) if requirement_id == "BCP-01" else []
    if exercise_ambiguity:
        uncertainties.append("The source contains multiple exercise/test identifiers; one document does not "
            "establish that completion and achieved metrics belong to the same exercise.")
    incomplete = any("incomplete:" in issue for issue in uncertainties)
    kind_review = source_kind_review_candidates(evaluation)
    action = "vendor_followup"
    if incomplete:
        action = "analyst_source_validation"
        dimensions, question = ["source_context"], adverse_review_priority(evaluation) + ("Review the full already supplied original manually; bounded "
            "candidate extraction is incomplete, so it cannot establish which technical evidence is missing. "
            "Preserve its positive and adverse statements as unconfirmed. Request additional evidence only after "
            "an analyst confirms an actual information gap in the original.")
        if ADJACENT_DURATION_LIMITATION in uncertainties:
            question += (" Bind the separately cited neighboring recovery statements to the same dated exercise/metric "
                "and establish the complete achieved duration against the captured customer limits.")
    elif kind_review:
        action = "analyst_source_validation"
        dimensions, question = ["source_kind"], adverse_review_priority(evaluation) + ("Review the already supplied cited technical claims against the full "
            "original and validate its source type, claim meanings and bindings before relying on them. Preserve positive and adverse claims "
            "as unconfirmed; absent genre boilerplate does not establish a missing vendor document. "
            "Request additional evidence only after an analyst confirms an actual information gap.")
    elif (requirement_id == "ENC-01" and evaluation["preview"]["conflicts"]
            and _tls_conflict_identity_ambiguous(facts)):
        # Historical comparison subjects omit endpoint qualifiers. Opposing
        # statements on distinct primary/alternate endpoints are not evidence
        # of a same-endpoint conflict; keep them and clarify their bindings.
        dimensions, question = _tls_binding_question()
        uncertainties.append("Normalized listener/port subjects do not establish that differently qualified "
            "source statements concern the same endpoint; a same-endpoint conflict remains unverified.")
    elif requirement_id == "BCP-01" and _dr_conflicts_need_date_binding(evaluation):
        action = "analyst_source_validation"
        dimensions, question = ["exercise_binding"], ("Review the retained exercise identities and dates before "
            "requesting a correction: differing dated recovery results within the customer limits alone do not "
            "establish a contradiction. Confirm which statements concern the same exercise; keep all results "
            "unconfirmed and request vendor clarification only after an analyst identifies an actual information gap.")
    elif evaluation["preview"]["conflicts"]:
        dimensions, question = ["conflicting_sources"], ("Reconcile the conflicting cited technical statements "
            "for this requirement and identify the current endpoint configuration or same-exercise result; "
            "retain both original accounts and provide the dated record supporting the correction.")
    elif exercise_ambiguity:
        dimensions, question = ["exercise_binding"], ("Identify one dated exercise and tie its completion, "
            "achieved objectives and tested service/dependency scope to that same exercise; the cited original "
            "contains multiple exercise identifiers, so its results cannot be combined merely because they share a file.")
    elif not facts and evaluation["sources"] and any(
            source["extracted"][field] is None or str(source["extracted"][field]).casefold()
            != str(source["declared"][field]).casefold()
            for source in evaluation["sources"] for field in ("service", "environment", "date", "kind")):
        dimensions, question = ["source_context"], ("Provide current technical evidence for the assessed service and "
            "environment with an explicit observation date and document type, resolving the cited source/declaration "
            "mismatch or missing context before relying on its technical statements.")
    elif requirement_id == "ENC-01":
        dimensions, question = _tls_question(facts, mapping.threshold)
    else:
        dimensions, question = _dr_question(facts, mapping.threshold)
    _text(question, 1200)
    fingerprint = row_fingerprint(model, row)
    citations, omitted = _citations(row, evaluation, (*kind_review, *exercise_ambiguity))
    citation_notice = (f'Citation summary limited to 32 quotations; {omitted} additional quotations are omitted. '
        'Review the full retained originals and candidate evaluation for all adverse and opposing accounts.' if omitted else '')
    if citation_notice:
        uncertainties.append(citation_notice)
    draft = {"schema_version": 1, "generator_version": GENERATOR_VERSION,
        "requirement_id": requirement_id, "action": action, "question": question, "dimensions": dimensions,
        "citations": citations, "citation_omitted_count": omitted, "citation_limit_notice": citation_notice,
        "uncertainties": uncertainties,
        "threshold": mapping.threshold.describe(), "customer_policy_id": mapping.requirement.customer_policy_id,
        "policy_version": mapping.requirement.policy_version, "service": mapping.requirement.service,
        "environment": mapping.requirement.environment, "row_fingerprint": fingerprint}
    draft["fingerprint"] = _digest({key: draft[key] for key in
        ("generator_version", "requirement_id", "row_fingerprint", "question", "dimensions")})
    return draft


def validate_followup(record):
    """Validate a detached bounded historical record, including inert old generators."""
    if type(record) is not dict or set(record) != _FIELDS or type(record["schema_version"]) is not int or record["schema_version"] != 1:
        raise ValueError("Unsupported follow-up record.")
    for key, limit in (("generator_version", 80), ("requirement_id", 80), ("question", 1200)):
        _text(record[key], limit)
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", record["requirement_id"]) is None:
        raise ValueError("Invalid follow-up requirement.")
    dimensions = record["dimensions"]
    if type(dimensions) is not list or not 1 <= len(dimensions) <= 8 or any(type(d) is not str for d in dimensions) or len(set(dimensions)) != len(dimensions):
        raise ValueError("Use distinct bounded follow-up dimensions.")
    for dimension in dimensions:
        _text(dimension, 80)
    for key in ("request_fingerprint", "row_fingerprint", "draft_fingerprint"):
        _hex(record[key])
    _timestamp(record["action_recorded_at"])
    if type(record["action_index"]) is not int or not 0 <= record["action_index"] < 16:
        raise ValueError("Invalid follow-up action ordinal.")
    if record["request_fingerprint"] != _digest({key: value for key, value in record.items() if key != "request_fingerprint"}):
        raise ValueError("Follow-up record fingerprint differs.")
    return json.loads(json.dumps(record))


def record_followup(model, actions, requirement_id, *, draft_fingerprint, rationale,
                    confirms_insufficiency, recorded_at, analyst="Synthetic reviewer"):
    """Keep generated question and human rationale separate under existing review gates."""
    _hex(draft_fingerprint)
    _timestamp(recorded_at)
    if type(actions) not in (tuple, list) or len(actions) >= 16:
        raise ValueError("Follow-up action history is full or unavailable.")
    draft = draft_followup(model, requirement_id)
    if draft is None or draft["fingerprint"] != draft_fingerprint:
        raise ValueError("Follow-up draft is stale or unavailable.")
    if draft['action'] != 'vendor_followup':
        raise ValueError("Complete the proposed source validation with an analyst before requesting vendor evidence.")
    revised, _ = record_upload_review(model, actions, requirement_id, "Request Evidence", draft["question"],
        confirms_insufficiency=confirms_insufficiency, analyst=analyst)
    # Discard the generated discussion annotation, retaining its insufficiency
    # review. Exactly one annotation records the analyst's own explanation.
    updated = record_action(revised, actions, requirement_id, "Request Evidence", rationale)
    updated = (*updated[:-1], replace(updated[-1], recorded_at=recorded_at))
    current = draft_followup(revised, requirement_id)
    record = {"schema_version": 1, "generator_version": GENERATOR_VERSION,
        "requirement_id": requirement_id, "question": current["question"], "dimensions": current["dimensions"],
        "row_fingerprint": current["row_fingerprint"], "action_recorded_at": recorded_at,
        "draft_fingerprint": current["fingerprint"], "action_index": len(updated) - 1}
    record["request_fingerprint"] = _digest(record)
    return revised, updated, validate_followup(record)


def current_followup(model, actions, followups, requirement_id):
    """Return only a generated request tied to the actual latest current annotation."""
    try:
        latest = next(((index, action) for index, action in reversed(list(enumerate(actions)))
                       if action.requirement_id == requirement_id), None)
        if latest is None:
            return None
        index, action = latest
        if action.action != "Request Evidence" or action not in active_actions(model, actions):
            return None
        draft = draft_followup(model, requirement_id)
        if draft is None or draft['action'] != 'vendor_followup':
            return None
        records = [validate_followup(record) for record in followups]
        for record in reversed(records):
            if record["requirement_id"] == requirement_id:
                if (record["generator_version"] == GENERATOR_VERSION and record["action_index"] == index
                        and record["action_recorded_at"] == action.recorded_at
                        and record["row_fingerprint"] == action.fingerprint == draft["row_fingerprint"]
                        and record["question"] == draft["question"] and record["dimensions"] == draft["dimensions"]
                        and record["draft_fingerprint"] == draft["fingerprint"]):
                    return record
                return None
    except (ValueError, TypeError, AttributeError, KeyError):
        return None
    return None


def followup_history(model, actions, followups):
    records = [validate_followup(record) for record in followups]
    current = {rid: current_followup(model, actions, records, rid)
               for rid in {record["requirement_id"] for record in records}}
    return [dict(record, status="Current" if current[record["requirement_id"]] == record else "Stale context",
                 semantic_confirmation=False, governed_decision=False) for record in records]


def stale_active_followup_requirements(model, actions, followups):
    """Find source-current annotations whose generated question needs re-review.

    Legacy annotations without a focused request stay unchanged. Already-inactive
    source-bound actions do not block a later explicit completion after response
    reassessment or a replacement human disposition.
    """
    latest = {action.requirement_id: (index, action) for index, action in enumerate(actions)}
    active = active_actions(model, actions)
    stale = set()
    for item in followups:
        record = validate_followup(item)
        selected = latest.get(record["requirement_id"])
        if selected is None:
            continue
        index, action = selected
        if (index == record["action_index"] and action.action == "Request Evidence"
                and action in active and action.fingerprint == record["row_fingerprint"]
                and action.recorded_at == record["action_recorded_at"]
                and current_followup(model, actions, followups, record["requirement_id"]) is None):
            stale.add(record["requirement_id"])
    return stale
