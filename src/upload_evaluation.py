"""Bounded deterministic candidates, not document understanding or factual approval.

Read already-bound text only. Typed TLS/DR services own threshold interpretation;
this adapter supplies hypothetical unconfirmed observations, never FactReviews.
"""
from dataclasses import asdict, replace
from datetime import date
from decimal import Decimal
from itertools import islice
import re

from src.control_assurance import DomainEvaluator, Observation
from src.evidence_source_validation import segment_id
from src.tls_assurance import TlsThreshold, evaluate_tls, tls_direction, TLS_SIGNALS
from src.dr_assurance import DrThreshold, evaluate_dr, dr_direction, DR_SIGNALS

VERSION = 'M7-Q2C1-candidates-16'
MAX_LINES = 2000
MAX_LINE_CHARS = 2000
MAX_FACTS = 128
CLAUSE_BREAKS = r';|(?<!\bhr\.)(?<!\bhrs\.)(?<!\bmin\.)(?<!\bmins\.)(?<=[.!?])\s+|\s+but\s+'
GENRES = {
    'policy': r'(?:(?:synthetic|vendor|customer|security|DR|recovery)\s+)*(?:policy|plan)(?:\s+(?:statement|objectives?))?',
    'configuration': r'(?:(?:synthetic|TLS)\s+)*(?:configuration|config)(?:\s+(?:export|report|record))?',
    'test': r'(?:(?:synthetic|DR|recovery|disaster recovery|TLS)\s+)*(?:exercise|test|scan)\s+(?:results?|report|record)',
}
MISSING_KIND = 'Source-stated kind is missing or ambiguous; uploader declaration is not verification.'
OPERATING_TYPE_LIMITATION = 'Policy, plan, assertion or unknown type is not technical operating proof for this requirement.'
ORGANIZATION_KIND_LIMITATION = 'Source kind is not accepted by the captured organization requirement.'
SECTION_CONTEXT_LIMITATION = ('Candidate extraction is incomplete: explicit illustrative/out-of-scope section '
    'heading requires manual full-original binding review.')
ADJACENT_DURATION_LIMITATION = ('Candidate extraction is incomplete: adjacent-line additive recovery duration '
    'requires manual full-original exercise/metric binding review.')

LIMITATION = ('Conservative English/ISO-date candidate extraction for TLS listener configuration/scan statements '
    'and achieved DR exercise metrics only. Every fact and comparison is unconfirmed. '
    'Other controls and unsupported wording need manual review. No vendor approval, authoritative control outcome, '
    'verified scope, complete standards assurance, external AI or risk reduction.')
TLS = DomainEvaluator(VERSION, evaluate_tls, tls_direction, TLS_SIGNALS)
DR = DomainEvaluator(VERSION, evaluate_dr, dr_direction, DR_SIGNALS)


def _lines(bound):
    for ordinal, segment in enumerate(bound.document.segments, 1):
        for line in segment.text.splitlines():
            if line.strip():
                yield ordinal, segment.location, line.strip()


def _citation(bound, ordinal, location, quote):
    return dict(document_id=bound.source.document_id, source_id=segment_id(bound.source.document_id, ordinal),
                source_fingerprint=bound.fingerprint, filename=bound.document.filename, location=location, quote=quote)


def _qualified_section_heading(line, assessed_environment):
    """Recognize explicit headings only; never guess where their sections end."""
    heading = line.lstrip('#* ').rstrip('* ').strip()
    if re.fullmatch(r'(?:examples?|hypothetical(?: examples?)?)\s*:', heading, re.I):
        return True
    environment = re.fullmatch(
        r'(production|test|staging|development|sandbox|non-production)\s+environment'
        r'(?:\s+(?:results?|observations?))?\s*:', heading, re.I)
    return bool(environment and environment.group(1).casefold() != assessed_environment.casefold())


def _context(bound, intake, family, age):
    scanned = list(islice(_lines(bound), MAX_LINES + 1))
    truncated = len(scanned) > MAX_LINES or any(len(r[2]) > MAX_LINE_CHARS for r in scanned)
    rows = [r for r in scanned[:MAX_LINES] if len(r[2]) <= MAX_LINE_CHARS]
    fields = {'service': [], 'environment': [], 'date': []}
    traces = []
    kinds = set()
    type_denials = []
    denied_kinds = set()
    section_qualification = False
    for ordinal, location, line in rows:
        if _qualified_section_heading(line, intake.environment):
            section_qualification = True
            traces.append({**_citation(bound, ordinal, location, line),
                           'field': 'section_context', 'value': line})
        for field, pattern in (
            ('service', r'^Service\s*:\s*(.+?)\s*[.;]?$'),
            ('environment', r'^Environment\s*:\s*(production|test)\s*[.;]?$'),
            ('date', r'^(?:Observation|Observed|Test|Exercise|Scan|Configuration)(?: date)?\s*:\s*(\d{4}-\d{2}-\d{2})\s*[.;]?$'),
        ):
            match = re.search(pattern, line, re.I)
            if match:
                value = match.group(1).strip()
                if field == 'date':
                    try: value = date.fromisoformat(value).isoformat()
                    except ValueError: value = 'invalid date: ' + value
                fields[field].append(value)
                traces.append({**_citation(bound, ordinal, location, line), 'field': field, 'value': value})
        # Source wording, not the uploader's label, must identify technical material.
        prior_kinds = set(kinds)
        genre = re.sub(r'^(?:(?:document|evidence|artifact)(?: type)?\s*:\s*|this is (?:a |an )?|these are )', '', line, flags=re.I)
        for kind, pattern in GENRES.items():
            denial = re.search(r"(?:\b(?:not|never|no|neither)|n't)\s+(?:(?:a|an|the|actual|real)\s+)*" + pattern + r'(?=$|[\s.!?;:,])', line, re.I)
            if denial:
                type_denials.append(line)
                denied_kinds.add(kind)
                traces.append({**_citation(bound, ordinal, location, line), 'field': 'kind', 'value': 'negated ' + kind + ' source-type declaration'})
            elif re.fullmatch(pattern + r'[.!]?', genre, re.I):
                kinds.add(kind)
        for kind in kinds - prior_kinds:
            traces.append({**_citation(bound, ordinal, location, line), 'field': 'kind', 'value': kind})
    extracted = {k: values[0] if len(set(v.casefold() for v in values)) == 1 else None for k, values in fields.items()}
    extracted['kind'] = next(iter(kinds)) if len(kinds) == 1 and not kinds.intersection(denied_kinds) else None
    declared = dict(service=bound.source.service, environment=bound.source.environment,
                    date=bound.source.observed_on.isoformat() if bound.source.observed_on else None,
                    kind=bound.source.evidence_kind)
    issues = (['Candidate extraction is incomplete: line/context budget exceeded; manually review the full original.']
              if truncated or len(traces) > MAX_FACTS else [])
    if family == 'BCP-01':
        adjacent = _adjacent_duration_citations(bound, rows, extracted['kind'], extracted['date'])
        if adjacent:
            traces.extend(adjacent)
            issues.append(ADJACENT_DURATION_LIMITATION)
            if len(traces) > MAX_FACTS:
                issues.append('Candidate extraction is incomplete: context budget exceeded; manually review the full original.')
    if section_qualification:
        issues.append(SECTION_CONTEXT_LIMITATION)
    if kinds.intersection(denied_kinds) or (not kinds and bound.source.evidence_kind in denied_kinds): issues.append('Source explicitly denies its technical document type; declarations cannot establish operating evidence.')
    traces = traces[:MAX_FACTS]
    for field in ('service', 'environment', 'date', 'kind'):
        value = extracted[field]
        if value is None: issues.append(MISSING_KIND if field == 'kind' else 'Source-stated ' + field + ' is missing or ambiguous; uploader declaration is not verification.')
        elif str(value).casefold() != str(declared[field]).casefold():
            issues.append(f'Source-stated {field} ({value}) differs from uploader declaration ({declared[field]}).')
    if extracted['service'] and extracted['service'].casefold() != intake.service.casefold(): issues.append('Source service differs from assessed service.')
    if extracted['environment'] and extracted['environment'].casefold() != intake.environment.casefold(): issues.append('Source environment differs from assessed environment.')
    try:
        observed = date.fromisoformat(extracted['date'])
    except (TypeError, ValueError):
        observed = None
    if observed is None or not 0 <= (intake.as_of-observed).days <= age:
        issues.append(f'Source-stated date is missing, invalid, future or older than {age} days.')
    acceptable = ('configuration', 'test') if family == 'ENC-01' else ('test',)
    if extracted['kind'] not in acceptable or bound.source.evidence_kind not in acceptable:
        issues.append(OPERATING_TYPE_LIMITATION)
    kind_status = ('stated' if extracted['kind'] is not None else
                   'contradictory' if kinds or type_denials else 'unresolved')
    return rows, extracted, declared, traces, tuple(dict.fromkeys(issues)), observed, kind_status


def source_kind_review_candidates(evaluation):
    """Retained lexical claims needing type validation, never operating proof.

    Current matching source context may still contain unsupported technical
    wording. Retain that uncertainty for analyst interpretation along with type;
    do not turn either parser limitation into a request for the same document.
    Scope/date conflicts and locally qualified claims retain their abstention.
    This routes analyst attention; it does not make any candidate eligible.
    """
    kind_issues = {MISSING_KIND, OPERATING_TYPE_LIMITATION, ORGANIZATION_KIND_LIMITATION}
    sources = {source['document_id']: source for source in evaluation['sources']
               if source['source_kind_status'] == 'unresolved'
               and set(source['uncertainties']) <= kind_issues}
    return [fact for fact in evaluation['facts'] if fact['document_id'] in sources
            and not fact['eligible_for_preview'] and not fact['local_context_uncertainties']]


def adverse_review_priority(evaluation):
    """Keep an eligible exception ahead of type review without requesting files."""
    adverse = next((fact for fact in evaluation['facts']
                    if fact['eligible_for_preview'] and fact['direction'] == 'adverse'), None)
    if adverse is None:
        return ''
    comparison = adverse['comparison']
    if len(comparison) > 320:
        comparison = 'see the exact adverse quotations and captured customer threshold'
    return ('First triage the cited unconfirmed candidate threshold breach: ' + comparison + '. '
            'Verify source meanings and endpoint/exercise bindings; retain opposing accounts '
            'before drawing conclusions. ')


def evaluate_uploads(intake, bounds, requirement_id, threshold):
    """Return source-bound Observation candidates and a separate if-confirmed preview.

    No complete-scope coverage is inferred, including from claims of full coverage.
    This narrow extractor consequently cannot propose a whole-control Met.
    """
    evaluator = TLS if requirement_id == 'ENC-01' else DR
    policy=getattr(intake,'methodology',None)
    rule=next((r for r in policy.definition['requirements'] if r['id']==requirement_id),None) if policy else None
    max_age_days=rule['max_age_days'] if rule else 90 if requirement_id=='ENC-01' else threshold.max_test_age_days
    observations, facts, sources, eligible = [], [], [], []
    for bound in bounds:
        rows, extracted, declared, traces, issues, observed, kind_status = _context(bound, intake, requirement_id, max_age_days)
        if rule and bound.source.evidence_kind not in rule['evidence_kinds']:
            issues += (ORGANIZATION_KIND_LIMITATION,)
        source_record = dict(document_id=bound.source.document_id, filename=bound.document.filename,
                             extracted=extracted, declared=declared, source_kind_status=kind_status,
                             context_citations=traces, uncertainties=list(issues))
        sources.append(source_record)

        first_fact = len(facts)
        line_uncertainty = ()
        source_line = None

        def add(dimension, value, ordinal, location, quote, subject, uncertainty=()):
            if len(facts) - first_fact >= MAX_FACTS:
                message = 'Candidate extraction is incomplete: fact budget exceeded; manually review the full original.'
                if message not in source_record['uncertainties']: source_record['uncertainties'].append(message)
                return
            direction_source = replace(bound.source, evidence_kind=extracted['kind'] or 'assertion', observed_on=observed)
            observation = Observation(f'{requirement_id}-{bound.source.document_id}-{len(observations)}', dimension,
                value, segment_id(bound.source.document_id, ordinal), bound.fingerprint, location, source_line or quote, subject,
                True, '')
            direction = evaluator.direction(threshold, observation, direction_source)
            observation = replace(observation, concern='potential_exception' if direction == 'adverse' else '')
            observations.append(observation)
            limitation = tuple(dict.fromkeys((*issues, *line_uncertainty, *uncertainty)))
            facts.append({**asdict(observation), 'document_id': bound.source.document_id,
                          'filename': bound.document.filename, 'confirmed': False, 'direction': direction,
                          'confidence': 'explicit phrase candidate; meaning unverified', 'uncertainties': list(limitation),
                          'local_context_uncertainties': list(line_uncertainty),
                          'comparison': _comparison(observation, threshold, direction),
                          'eligible_for_preview': not limitation})
            if not limitation and (direction != 'unknown' or dimension in ('enabled_version', 'disabled_version')): eligible.append((observation, direction_source))

        for ordinal, location, line, source_line in _clauses(rows):
            line_uncertainty = _line_uncertainties(line, intake.environment, observed, intake.as_of, max_age_days)
            if re.search(r'\b(?:except|or|while|until|alternatively|otherwise|instead|rather)\b|\bbut\s+not\b|;\s*not\b|\?', source_line, re.I):
                line_uncertainty += ('Enclosing source line contains an exception, alternative, qualification or question; verify the complete context before a current comparison.',)
            line_uncertainty += _enclosing_qualifications(source_line, line, intake.environment, observed, intake.as_of, max_age_days)
            # Keep limitations and exclusions even when metric extraction is unavailable.
            scope_marker = bool(re.search(r'\b(exclud\w*|not tested|untested|incomplete)\b', line, re.I))
            negated_scope = scope_marker and bool(re.search(r"\b(?:no|none|never|not|neither|without|cannot)\b[^;.!?]*\b(?:exclud\w*|untested|incomplete)\b|n't\b[^;.!?]*\bexclud\w*", line, re.I))
            excluded = scope_marker and not negated_scope
            if negated_scope:
                add('unresolved_exclusion', line, ordinal, location, line, 'unresolved scope statement',
                    ('Negated or ambiguous exclusion clause; it cannot establish an exercise deficiency or full coverage.',))
            if requirement_id == 'ENC-01':
                port_observation = _explicit_tls_port_observation(line)
                if port_observation is not None:
                    subject, version = port_observation
                    # A port may carry an environment modifier before gateway/admin.
                    # Verify the entire recognized subject, not only adjacent words.
                    port_environments = re.findall(
                        r'\b(production|test|staging|development|sandbox)\b', subject, re.I)
                    port_uncertainty = (
                        ('Port subject names an environment outside assessed scope.',)
                        if any(env.casefold() != intake.environment.casefold() for env in port_environments)
                        else ()
                    )
                    line_uncertainty += port_uncertainty
                    add('enabled_version', version, ordinal, location, line, subject, port_uncertainty)
                    continue
                versions = list(re.finditer(r'\bTLS\s*v?\s*1\.([0-3])\b', line, re.I))
                if not versions: continue
                listener = re.search(r'\b(listener|endpoint)\s+([a-z0-9][a-z0-9_.:/-]*)', line, re.I)
                subject = listener.group(1).lower() + ' ' + listener.group(2).rstrip(':,.') if listener else 'unspecified endpoint'
                uncertainty = [] if listener else ['Listener/endpoint identity is missing; do not infer fleet coverage.']
                heading = line[:versions[0].start()]
                known_heading = (r'\s*(?:(?:primary|alternate|production|test|staging|development|sandbox)\s+){0,2}'
                                 r'(?:listener|endpoint)\s+[A-Za-z0-9][A-Za-z0-9_.:/-]*\s*:?\s*')
                if not (re.fullmatch(r'\s*', heading) or re.fullmatch(known_heading + r'(?:enabled(?: protocols?)?\s*[:=]\s*)?', heading, re.I)
                        or re.fullmatch(r'\s*enabled(?: protocols?)?\s*[:=]\s*', heading, re.I)):
                    uncertainty.append('Unrecognized protocol-clause prefix; validate its qualification before comparing current activation.')
                enabled, disabled, unresolved, pending = [], [], [], []
                for i, match in enumerate(versions):
                    tail = line[match.end():versions[i+1].start() if i+1 < len(versions) else len(line)]
                    pending.append((i, 10 + int(match.group(1))))
                    if i+1 < len(versions) and re.fullmatch(r'[\s,]*(?:and)?[\s,]*', tail, re.I):
                        continue  # A contiguous subgroup shares its next explicit state.
                    group_head = line[:versions[pending[0][0]].start()]
                    state = _tls_state(tail, group_head)
                    target = disabled if state == 'disabled' else enabled if state == 'enabled' else unresolved
                    target.extend(value for _, value in pending)
                    pending = []
                unresolved.extend(value for _,value in pending)
                if len(list(re.finditer(r'\b(listener|endpoint)\s+[a-z0-9][a-z0-9_.:/-]*', line, re.I))) > 1:
                    subject = 'ambiguous endpoints'
                    uncertainty.append('Multiple endpoint identities in one clause; review protocol-to-endpoint association.')
                for version in enabled:
                    add('enabled_version', version, ordinal, location, line, subject, uncertainty)
                for version in disabled:
                    add('disabled_version', version, ordinal, location, line, subject, uncertainty)
                if {10,11} <= set(disabled): add('legacy_rejected', True, ordinal, location, line, subject, uncertainty)
                if unresolved:
                    add('reported_versions', ', '.join('TLS 1.'+str(v-10) for v in unresolved), ordinal, location, line, subject,
                        (*uncertainty, 'Supported-version wording is not enabled configuration or operating evidence.'))
                if excluded:
                    add('unresolved_exclusion', line, ordinal, location, line, subject, (*uncertainty, 'TLS inventory/scan coverage effect requires manual source interpretation.'))
            else:
                subject = 'exercise for ' + (extracted['service'].casefold() if extracted['service'] else 'unspecified service')
                if excluded:
                    exercise_scope = bool(re.search(r'\bfrom (?:(?:the|this) )?(?:(?:recovery|DR|completed) )?(?:exercise|test|testing)\b(?!\s+(?:results?|reports?|documents?))|\b(?:exercise|test|testing) (?:scope )?exclud|\b(?:exercise|test) (?:scope|exclusions?)\s*:|\b(?:not tested|untested)\b', line, re.I))
                    if extracted['kind'] == 'test' and exercise_scope and _affirmative_exclusion(line):
                        add('scope_complete', False, ordinal, location, line, subject)
                    else:
                        add('unresolved_exclusion', line, ordinal, location, line, subject, ('Exclusion is not explicitly associated with actual exercise/testing scope; report omissions are not operating deficiencies.',))
                if re.search(r'\b(?:exercise|test) (?:was )?completed|\bcompleted (?:recovery |DR )?(?:exercise|test)', line, re.I):
                    add('completed', not bool(re.search(r'\b(?:not|never)\s+completed\b', line, re.I)), ordinal, location, line, subject)
                if not re.search(r'\b(RTO|RPO)\b', line, re.I): continue
                for dimension, value, uncertainty in _dr_metrics(line, extracted['kind'], source_line):
                    add(dimension, value, ordinal, location, line, subject, uncertainty)
        if any('incomplete:' in message for message in source_record['uncertainties']):
            for fact in facts[first_fact:]:
                fact['eligible_for_preview'] = False
                fact['uncertainties'] = list(dict.fromkeys((*fact['uncertainties'], *source_record['uncertainties'])))
            eligible = [(f,s) for f,s in eligible if s.document_id != bound.source.document_id]
    result = evaluator.evaluate(threshold, tuple(eligible), intake.as_of)
    adverse = [f for f in facts if f['direction'] == 'adverse']
    missing = [c for c in result.checks if c.status == 'missing']
    next_action = (('Validate the cited noncompliant listener and obtain its dated configuration/protocol-rejection scan.' if requirement_id == 'ENC-01' else
                   'Validate the achieved objectives and exclusions; request a corrective exercise covering excluded dependencies.') if adverse else
                  'Resolve source date/type/scope discrepancies and confirm candidate meanings; obtain missing technical coverage or operating proof.')
    evaluation = {
        'requirement_id': requirement_id, 'extractor_version': VERSION, 'threshold': threshold.describe(),
        'status': 'Unverified threshold concern' if adverse else 'Unverified evidence review',
        'authoritative': False, 'semantic_confirmation': False, 'facts': facts, 'sources': sources,
        'preview': {'basis': 'Hypothetical comparison of eligible candidates only, if individually confirmed; not a control result.',
                    'outcome_if_confirmed': result.outcome, 'conflicts': [asdict(c) for c in result.checks if c.status == 'conflict'],
                    'missing_dimensions': [c.dimension for c in missing]},
        'next_action': next_action, 'limitations': LIMITATION,
    }
    if source_kind_review_candidates(evaluation):
        evaluation['next_action'] = adverse_review_priority(evaluation) + ('Review the already supplied cited claims and validate their source type '
            'against the full original; a missing genre header is not a missing vendor document. '
            'Request additional evidence only after an analyst confirms an actual information gap.')
        if result.outcome == 'Evidence Missing':
            evaluation['preview']['outcome_if_confirmed'] = 'Needs Review'
        evaluation['preview']['basis'] += ' Unresolved source type requires analyst validation; missing dimensions do not establish absent documents.'
    if any(SECTION_CONTEXT_LIMITATION in source['uncertainties'] for source in sources):
        evaluation['next_action'] = adverse_review_priority(evaluation) + ('Review the cited section qualification '
            'and full original manually; section boundaries and technical claim bindings are unresolved. '
            'No comparison from that source is eligible until its context is established.')
    elif any(ADJACENT_DURATION_LIMITATION in source['uncertainties'] for source in sources):
        evaluation['next_action'] = adverse_review_priority(evaluation) + ('Review the separately cited neighboring '
            'recovery statements against the full original; their exercise/metric binding and complete achieved '
            'duration require analyst validation before requesting vendor evidence.')
    return tuple(observations), evaluator, evaluation


def _clauses(rows):
    """Keep independent assertions/negations separate; retain exact source spans."""
    for ordinal, location, line in rows:
        for clause in re.split(CLAUSE_BREAKS, line, flags=re.I):
            if clause.strip():
                yield ordinal, location, clause.strip(), line


def _enclosing_qualifications(parent, assertion, environment, observed, as_of, max_age):
    """Import qualifying fragments, not separately asserted opposing observations."""
    issues = []
    for fragment in re.split(CLAUSE_BREAKS, parent, flags=re.I):
        fragment = fragment.strip()
        if not fragment or fragment == assertion:
            continue
        independent = re.search(r'\bTLS\s*v?\s*1\.[0-3]\s+(?:(?:is|are|was|were)\s+)?(?:not\s+)?(?:enabled|disabled|allowed|accepted|rejected|blocked)\b|\b(?:RTO|RPO)\s*(?::|=|was|of)?\s*\d|\b(?:was|were|is|are)\s+(?:not\s+)?excluded\b|\b(?:exercise|test)\s+(?:was\s+)?completed\b', fragment, re.I)
        if not independent and _explicit_tls_port_observation(fragment) is not None:
            independent = True
        if not independent:
            issues.extend(_line_uncertainties(fragment, environment, observed, as_of, max_age))
    return tuple(dict.fromkeys(issues))


def _line_uncertainties(line, assessed_environment, source_date, as_of, max_age_days):
    """Every fact type inherits local scope/time limitations, not just metrics."""
    issues = []
    if '?' in line:
        issues.append('Interrogative source clause is not an affirmative observation.')
    for match in re.finditer(r'\b\d{4}-\d{2}-\d{2}\b', line):
        try: clause_date = date.fromisoformat(match.group())
        except ValueError:
            issues.append('Clause-local date is invalid; establish the observation date.')
            continue
        if clause_date != source_date or not 0 <= (as_of-clause_date).days <= max_age_days:
            issues.append('Clause-local date differs from the source observation date or is stale/future; do not re-date this fact from the document header.')
    if re.search(r'\b(?:in|during|from|year)\s+(?:19|20)\d{2}\b(?!-\d)|\b(?:19|20)\d{2}\s+(?:exercise|test|results)\b', line, re.I):
        issues.append('Clause-local year does not establish its own complete current observation date; verify the exercise/date binding.')
    modifier_groups = re.findall(r'\b((?:(?:production|test|staging|development|sandbox|primary|alternate)\s+){1,2})(?:environments?|listeners?|endpoints?|ports?)\b', line, re.I)
    environments = [value for group in modifier_groups for value in re.findall(r'\b(production|test|staging|development|sandbox)\b', group, re.I)]
    environments += re.findall(r'\benvironment\s*:\s*(production|test|staging|development|sandbox)\b', line, re.I)
    if (any(value.casefold() != assessed_environment.casefold() for value in environments)
            or re.search(r'\bnon-production\b', line, re.I)):
        issues.append('Source clause states an environment outside the assessed environment or an unspecified non-production scope.')
    if re.search(r'\b(?:historical|previously|formerly|past|old|example|hypothetical|planned|proposed|scheduled|will|should|target|can|could|would|may|might|unless|if|when|potential|possible|potentially|possibly|maybe|perhaps|pending)\b|\bonly (?:if|when)\b', line, re.I):
        issues.append('Historical, hypothetical, conditional or ambiguous source clause; establish its own date and current meaning.')
    other_negations = re.sub(r'\bnot (?:enabled|allowed|accepted|tested)\b', '', line, flags=re.I)
    if re.search(r"\b(?:no|none|never|neither|nor|cannot|without|not)\b|n't\b", other_negations, re.I):
        issues.append('Negated source clause; verify its meaning explicitly before any current comparison.')
    return tuple(issues)


def _affirmative_exclusion(clause):
    """A test-labelled file is not evidence that every mentioned exclusion occurred.

    Only direct passive/active occurrence wording is eligible for comparison;
    other scope mentions remain source-cited unresolved observations.
    """
    entity = r'(?P<object>[A-Za-z0-9][A-Za-z0-9 _./()\-]{0,200}?)'
    exercise = r'(?:(?:the|this)\s+)?(?:(?:recovery|DR|completed)\s+)?(?:exercise|test|testing)'
    suffix = (r'(?:\s+on\s+\d{4}-\d{2}-\d{2})?'
              r'(?:\s+in\s+(?:the\s+)?(?:production|test|staging|development|sandbox)\s+environment)?'
              r'\s*[.,!]?\s*')
    passive = re.fullmatch(entity + r'\s+(?:was|were|is|are)\s+(?:excluded|not tested|untested)\s+(?:from|in)\s+' + exercise + suffix, clause, re.I)
    active = re.fullmatch(r'(?:(?:the|completed|recovery|DR|production)\s+){0,3}(?:exercise|test|testing)\s+(?:scope\s+)?exclud(?:ed|es)\s+' + entity + suffix, clause, re.I)

    match = passive or active
    if not match: return False
    # Entity slots are identifiers/noun labels, not a place for omitted predicates,
    # report associations or adverbial occurrence qualifications.
    object_text = match.group('object')
    # A dependency called "Reports API" or "Claims processing service" is
    # not a reported proposition. Reject reporting verbs in speaker context.
    reporting_predicate = re.match(
        r'^(?:(?:the|a|our)\s+)?(?:management|vendor|supplier|auditor|reviewer|operator|it)\s+'
        r'(?:(?:(?:also|explicitly|publicly|repeatedly|further|now)\s+){0,2})'
        r'(?:claims|reports|states)\b', object_text, re.I)
    if reporting_predicate:
        return False
    # Reject attribution based on the verb's syntactic tail, not an arbitrary
    # speaker whitelist. Product labels such as "The Reports API service"
    # must not be rejected simply because they contain "Reports".
    words = object_text.split()
    role_nouns = {
        'vendor', 'supplier', 'management', 'auditor', 'operator', 'reviewer',
        'team', 'department', 'committee', 'board', 'officer', 'staff',
        'assessor', 'representative', 'company', 'organization',
        'leadership', 'group',
    }
    reporting_verbs = {
        'reports', 'reported', 'claims', 'claimed', 'states', 'stated',
        'confirms', 'confirmed', 'says', 'said', 'notes', 'noted',
        'indicates', 'indicated', 'asserts', 'asserted',
    }
    for pos, word in enumerate(words):
        verb = word.casefold()
        if verb not in reporting_verbs or pos == 0 or pos == len(words) - 1:
            continue
        prefix = [w.casefold() for w in words[:pos]]
        suffix = [w.casefold() for w in words[pos + 1:]]
        if verb == 'states' and prefix[-1] == 'united':
            continue
        # Recognized speaker roles always outrank apparent API-name tails.
        if set(prefix) & role_nouns:
            return False
        # Limited, explicit noun-phrase grammar; versions and service qualifiers
        # remain labels, while "Acme confirms ..." is always attribution.
        noun_tail = (
            re.fullmatch(r'(?:api|apis)(?:\s+(?:service|platform|v\d+))?', ' '.join(suffix), re.I)
            or re.fullmatch(r'processing\s+(?:service|platform)(?:\s+v\d+)?', ' '.join(suffix), re.I)
        )
        if verb in {'claims', 'reports'} and noun_tail:
            continue
        return False
    return not re.search(r'\b(?:nothing|nobody|noone|none|zero|0|only|from|in|on|at|for|by|of|under|over|about|with|without|to|as|per|between|during|after|before|until|except|unless|while|if|when|report|document|appendix|details|that|false|says|said|stated|reported|claimed|denies|denied|alleges|alleged|asserts|asserted|according|suggests|suggested|mentions|mentioned|or|hypothetic\w*|possib\w*|potential\w*)\b|\b\w+ly\b', object_text, re.I)


def _explicit_tls_port_observation(clause):
    """Strict active-state port grammar; no status inferred from support or intent.

    The caller keeps the original source line, exact segment and local qualifiers.
    Never borrow a verb, port identity, or date from a neighbouring clause.
    """
    match = re.fullmatch(
        r'(?:(?:traffic|client sessions|connections)\s+(?:on|through)\s+)'
        r'(?P<subject>(?:(?:production|test|staging|development|sandbox|alternate|primary|legacy)\s+)*'
        r'(?:(?:gateway|admin|service)\s+)?port\s+(?P<port>\d{1,5}))\s+'
        r'(?:(?:currently|still)\s+)?(?:accept|accepts|allow|allows)\s+'
        r'TLS\s*v?\s*1\.(?P<minor>[0-3])(?:\s+connections)?[.!]?\s*',
        clause, re.I,
    )
    if match is None:
        return None
    port = int(match.group('port'))
    if not 1 <= port <= 65535:
        return None
    subject = re.sub(r'\s+', ' ', match.group('subject').strip()).casefold()
    return subject, 10 + int(match.group('minor'))


def _tls_state(tail, head=''):
    """Associate a state with the protocol itself, never another feature's verb."""
    clause = re.split(r';|(?<=[.!?])\s+', tail, maxsplit=1)[0]
    if re.search(r"\b(?:never|neither|nor|cannot|without|no longer)\b|n't\b", clause, re.I):
        return None
    # Accept the whole state expression, not an enabled prefix followed by an
    # unknown condition, alternative or exception. Explicit local scope is allowed.
    scope = (r'(?:\s+in\s+(?:the\s+)?(?:production|test|staging|development|sandbox)\s+environment'
             r'|\s+on\s+(?:(?:a|an|the)\s+)?(?:(?:primary|alternate)\s+)?'
             r'(?:(?:production|test|staging|development|sandbox)\s+)?(?:listeners?|endpoints?)'
             r'(?:\s+[A-Za-z0-9][A-Za-z0-9_.:/-]*)?)?')
    state = re.fullmatch(r'\s*(?:(?:is|are|was|were|remains?)\s+)?(not\s+)?'
                         r'(enabled|allowed|accepted|disabled|rejected|blocked|prohibited)'
                         + scope + r'\s*[.,:!]?\s*(?:and\s*)?', clause, re.I)
    if state:
        negative, word = state.groups()
        if negative:
            return 'disabled' if word.lower() in ('enabled','allowed','accepted') else None
        return 'enabled' if word.lower() in ('enabled','allowed','accepted') else 'disabled'
    if (re.search(r'(?:^|:)\s*enabled(?: protocols?)?\s*[:=]\s*$', head, re.I)
            and re.fullmatch(r'[\s.,:!]*(?:and[\s.,:!]*)?', clause, re.I)):
        if re.search(r"\b(?:not|never|no|none|neither|without|cannot)\b|n't\b", head, re.I):
            return None
        return 'enabled'
    return None


def _strict_compound_dr_metric(clause, kind):
    """Only a complete, affirmative achieved duration in technical test evidence.

    Never take the first hour value from an unfinished, qualified, or mixed
    statement. Other narrative durations remain for explicit analyst review.
    """
    if kind not in ('test', None):
        return None
    match = re.fullmatch(
        r'\s*(?:achieved|measured|observed|actual)\s+(RTO|RPO)\s+'
        r'(\d{1,4})\s+(?:hours?|hrs?)\s+(?:and\s+)?'
        r'(\d{1,2})\s+(?:minutes?|mins?)\s*[.!]?\s*',
        clause, re.I,
    )
    if not match:
        return None
    hours, minutes = int(match.group(2)), int(match.group(3))
    if not 0 <= hours <= 720 or not 0 <= minutes < 60:
        return None
    return 'achieved_' + match.group(1).lower() + '_minutes', hours * 60 + minutes


def _compound_duration_addendum(source_line, clause, metric_name=None):
    """Attach additive-duration uncertainty to the referenced achieved metric.

    Only complete achieved assertions transfer ownership; an explicit RTO/RPO
    label on an additive continuation overrides the previous metric. Unknown
    ownership conservatively retains uncertainty rather than a passing preview.
    """
    if not source_line or source_line.strip() == clause.strip():
        return ()
    own_match = re.search(r'\b(RTO|RPO)\b', clause, re.I)
    if not own_match:
        return ('Recovery metric identity is unclear; verify the entire exercise.',)
    target = (metric_name or own_match.group(1)).casefold()
    owner = None
    for fragment in re.split(CLAUSE_BREAKS, source_line, flags=re.I):
        fragment = fragment.strip()
        if not fragment:
            continue
        assertion = re.match(
            r'\s*(?:(?:we|the exercise|the recovery test|the completed DR exercise|the completed recovery exercise)\s+)?'
            r'(?:achieved|measured|observed|actual)\s+(RTO|RPO)\s+'
            r'\d+(?:\.\d+)?\s*(?:minutes?|mins?|hours?|hrs?)\b',
            fragment, re.I,
        )
        postfix = re.match(
            r'\s*(RTO|RPO)\s+\d+(?:\.\d+)?\s*'
            r'(?:minutes?|mins?|hours?|hrs?)\s+'
            r'(?:was|is)\s+(?:achieved|measured|observed)\b',
            fragment, re.I,
        )
        if assertion or postfix:
            # A coordinated achieved pair does not assign an unlabelled extra
            # duration to just its first metric. Preserve that ambiguity for both.
            metrics = {value.casefold() for value in re.findall(r'\b(RTO|RPO)\b', fragment, re.I)}
            owner = (assertion or postfix).group(1).casefold() if len(metrics) == 1 else None
        if fragment == clause.strip():
            continue
        duration = r'\d+(?:\.\d+)?\s*(?:(?:more|additional|extra|further)\s+)?(?:minutes?|mins?|hours?|hrs?)\b'
        additive = (
            re.search(r'\b(?:additional|extra|another|further|plus)\b[^;.!?]*' + duration, fragment, re.I)
            or re.search(r'\b(?:another|(?:an?|one)\s+(?:additional|extra|further|more))\s+'
                         r'(?:minutes?|mins?|hours?|hrs?)\b', fragment, re.I)
            or re.search(duration + r'[^;.!?]*\b(?:additional|extra|another|further|more)\b', fragment, re.I)
            or re.search(r'\b\d+(?:\.\d+)?\s+more\s+(?:minutes?|mins?|hours?|hrs?)\b', fragment, re.I)
            or re.search(duration + r'\s+in\s+addition\b', fragment, re.I)
        )
        if not additive:
            continue
        # "for RTO restoration" is stronger than preceding RPO ownership.
        labelled = re.findall(
            r'\b(?:for|of)\s+(RTO|RPO)\b|\b(RTO|RPO)\s+(?:replay|restoration|recovery|required|needed)\b',
            fragment, re.I,
        )
        explicitly_named = {g.casefold() for match in labelled for g in match if g}
        coordinated = re.findall(
            r'\b(?:for|of)\s+(RTO|RPO)\s+and\s+(RTO|RPO)\b',
            fragment, re.I,
        )
        explicitly_named.update(g.casefold() for pair in coordinated for g in pair)
        # Metric subjects at the start of an additive continuation own that
        # duration regardless of the following verb (took, required, needed).
        # Do not infer ownership from incidental "after observed RPO" mentions.
        subject = re.match(r'\s*(?:the\s+)?(RTO|RPO)\b', fragment, re.I)
        if subject:
            explicitly_named.add(subject.group(1).casefold())
        # A coordinated metric subject qualifies both measurements, not
        # just the first one: "RTO and RPO took an additional 60 minutes".
        paired_subject = re.match(
            r'\s*(?:the\s+)?(RTO|RPO)\s+and\s+(RTO|RPO)\b',
            fragment, re.I,
        )
        if paired_subject:
            explicitly_named.update(
                (paired_subject.group(1).casefold(), paired_subject.group(2).casefold())
            )
        # A single continuation may add different durations to both RTO and
        # RPO. Do not let the first match suppress uncertainty on the other.
        if target in explicitly_named or (not explicitly_named and (owner is None or owner == target)):
            return ('Additive recovery duration requires confirmation of the complete achieved metric.',)
    return ()


def _adjacent_duration_citations(bound, rows, kind, observed_date):
    """Qualify neighboring retained lines, never combine their factual quotations."""
    citations = []
    for prior, following in zip(rows, rows[1:]):
        continuation = following[2]
        if not re.match(r'^(?:the\s+)?(?:restoration|recovery|(?:RTO|RPO)(?:\s+and\s+(?:RTO|RPO))?)'
                        r'(?:\s+(?:restoration|recovery|replay))?\s+(?:required|needed|took)\b', continuation, re.I):
            continue
        # A matching date still needs manual exercise binding; a different date
        # or explicit other exercise is a boundary, not a transferable addendum.
        if any(value != observed_date for value in re.findall(r'\b\d{4}-\d{2}-\d{2}\b', continuation)):
            continue
        if re.search(r'\b(?:another|different|separate|next|previous|prior|second)\s+'
                     r'(?:(?:DR|recovery)\s+)?(?:exercise|test)\b', continuation, re.I):
            continue
        if prior[1] != following[1] and (prior[1].startswith('Page ') or following[1].startswith('Page ')):
            continue
        # The temporary delimiter is used only by the existing uncertainty detector.
        # Quotes and source identities always remain the two separate original spans.
        if any(dimension.startswith('achieved_') and not uncertainty
               and _compound_duration_addendum(prior[2] + '; ' + continuation, prior[2], dimension.split('_')[1])
               for dimension, _, uncertainty in _dr_metrics(prior[2], kind, prior[2])):
            citations.extend({**_citation(bound, ordinal, location, quote),
                              'field': 'adjacent_duration_context', 'value': quote}
                             for ordinal, location, quote in (prior, following))
    return citations


def _dr_metrics(line, kind, source_line=None):
    """Qualify each metric locally; simple coordinated achieved pairs may inherit.

    Compound/range durations and unsupported negation are unresolved, never a
    partially parsed favourable duration. Quote remains the complete original line.
    """
    for clause in re.split(CLAUSE_BREAKS, line, flags=re.I):
        compound = _strict_compound_dr_metric(clause, kind)
        if compound is not None:
            yield compound[0], compound[1], _compound_duration_addendum(source_line, clause)
            continue
        matches = list(re.finditer(r'\b(RTO|RPO)\s*(?:was|of|:|=)?\s*(\d+(?:\.\d+)?)\s*(minutes?|mins?|hours?|hrs?)?\b', clause, re.I))
        inherited = False
        for i, metric in enumerate(matches):
            prefix = clause[matches[i-1].end() if i else 0:metric.start()]
            suffix = clause[metric.end():matches[i+1].start() if i+1<len(matches) else len(clause)]
            coordinated = bool(re.fullmatch(r'[\s,]*(?:and)?[\s,]*', prefix, re.I))
            # Only known affirmative achievement syntax may qualify a metric.
            # Unknown actors/modals/qualifiers before the verb are not actual results.
            actor = r'(?:(?:a|the)\s+)?(?:completed\s+)?(?:(?:recovery|DR|disaster recovery)\s+)?(?:exercise|test)'
            subject = r'(?:(?:we|' + actor + r')\s+)?'
            lead = r'[\s,]*(?:and\s+)?' + subject
            direct = bool(re.fullmatch(lead + r'(?:achieved|actual|measured|observed)\s*', prefix, re.I))
            postfix = bool(re.fullmatch(lead, prefix, re.I) and re.match(r'\s*(?:(?:was|is)\s+)?(?:achieved|measured|observed)\b', suffix, re.I))
            actual = direct or postfix or bool(i and inherited and coordinated)
            uncertain = bool(re.search(r"\b(?:not|never|unmeasured|unobserved|target|objective|planned|example|hypothetical|goal|historical|previously|formerly|past|old|approximately|approximate|about|around|no longer|without)\b|n't\b", prefix + ' ' + suffix, re.I))
            compound = bool(re.match(r'\s*[,+]?\s*(?:and\s+)?\d', suffix)
                            or re.search(r'\d+(?:\.\d+)?\s*(?:minutes?|mins?|hours?|hrs?|seconds?|secs?)\b|\b(?:half|quarter|plus)\b', suffix, re.I))
            simple_suffix = bool(re.fullmatch(r'\s*(?:(?:was|is)\s+)?(?:(?:achieved|measured|observed)\s*)?(?:and\s*)?[.,:!\s]*', suffix, re.I))
            unit = metric.group(3)
            value = Decimal(metric.group(2)) * (60 if unit and unit.lower().startswith('h') else 1)
            # Recognize the same bounded lexical claim in an untyped original.
            # _context's missing-kind uncertainty still excludes it from preview;
            # neither uploader metadata nor this phrase establishes test evidence.
            resolved = actual and kind in ('test', None) and simple_suffix and not uncertain and not compound and unit and value == value.to_integral_value()
            inherited = bool(resolved)
            if resolved:
                yield ('achieved_'+metric.group(1).lower()+'_minutes', int(value),
                       _compound_duration_addendum(source_line, clause, metric.group(1)))
            else:
                yield 'unresolved_metric', metric.group(0), ('Achieved metric, actual exercise context, full duration or unambiguous units are missing; confirm the entire metric clause.',)


def _comparison(fact, threshold, direction):
    suffix = 'candidate exception; unconfirmed' if direction == 'adverse' else 'candidate only; unconfirmed'
    if isinstance(threshold, TlsThreshold) and fact.dimension in ('minimum_version', 'enabled_version'):
        return f'{fact.subject}: observed enabled TLS {fact.value//10}.{fact.value%10} vs customer minimum TLS {threshold.minimum_version//10}.{threshold.minimum_version%10} — {suffix}'
    if isinstance(threshold, DrThreshold) and fact.dimension.startswith('achieved_'):
        metric = 'RTO' if 'rto' in fact.dimension else 'RPO'
        maximum = threshold.max_rto_minutes if metric == 'RTO' else threshold.max_rpo_minutes
        return f'Achieved {metric} {fact.value} minutes vs customer maximum {maximum} minutes — {suffix}'
    return f'{fact.subject}: {fact.dimension}={fact.value} — {suffix}'


def source_metadata_suggestion(bound, intake):
    """Reuse recognized source context, never infer or verify upload metadata.

    Suggestions require explicit matching assessed scope and complete extraction.
    Fields remain independent: an ambiguous date never prevents a clear type from
    being offered, or becomes a date default. Stale dates remain stale on evaluation.
    """
    _, extracted, _, citations, issues, observed, _ = _context(bound, intake, 'ENC-01', 90)
    in_scope = (extracted['service'] and extracted['environment']
        and extracted['service'].casefold() == intake.service.casefold()
        and extracted['environment'].casefold() == intake.environment.casefold())
    updates = {}
    if in_scope and not any('incomplete:' in issue for issue in issues):
        if extracted['kind'] in GENRES:
            updates['kind'] = extracted['kind']
        if observed is not None and observed <= intake.as_of:
            updates['date'] = observed
    return extracted, updates, citations
