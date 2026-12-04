"""Bounded offline source reads and agent-authored research state."""
from urllib.parse import urlsplit
import copy

from .core import now
from .documents import digest, integer

QUESTIONS = ('necessity_demand', 'value_flow_rights', 'supply_valuation',
             'allocation_vesting_unlocks', 'liquidity', 'control_governance')
MAX_UNIQUE = 24
MAX_ATTEMPTS = 48
OP_ATTEMPTS = 3


def validate_urls(urls):
    if not isinstance(urls, list) or len(urls) > 24:
        raise ValueError('Supply at most 24 selected public HTTPS URLs.')
    for url in urls:
        if not isinstance(url, str) or not 1 <= len(url) <= 2048 or any(ord(c) < 33 for c in url):
            raise ValueError('Invalid source URL.')
        p = urlsplit(url)
        if p.scheme != 'https' or not p.hostname or p.username or p.password or p.port not in (443, None):
            raise ValueError('Expected public HTTPS URLs on port 443.')
    return list(dict.fromkeys(urls))


def initial_budget(snapshot=None):
    snapshot = snapshot or {}
    prior = snapshot.get('research_budget')
    if prior:
        budget = copy.deepcopy(prior)
    else:
        # Legacy work is conservatively counted; unavailable attempts are not free retries.
        urls = list(dict.fromkeys(snapshot.get('project_urls', [])))
        budget = {'attempts_used': len(snapshot.get('documents', [])), 'unique_urls': urls}
    budget.update(max_unique_sources=MAX_UNIQUE, max_attempts=MAX_ATTEMPTS,
                  max_operation_attempts=OP_ATTEMPTS, max_operation_network_seconds=60,
                  operation_attempts=0, deferred_urls=[],
                  exhausted=budget['attempts_used'] >= MAX_ATTEMPTS or len(budget['unique_urls']) >= MAX_UNIQUE)
    return budget


def init_questions(snapshot):
    snapshot.setdefault('question_coverage', {q: {'status': 'missing', 'notes': 'Not assessed by host agent.',
        'evidence_refs': [], 'review_required': False, 'attributed_to': None} for q in QUESTIONS})


def research_status(snapshot):
    init_questions(snapshot)
    gaps = [q for q, c in snapshot['question_coverage'].items()
            if c['status'] not in ('supported', 'not_applicable') or c.get('review_required')]
    conflicts = [q for q, c in snapshot['question_coverage'].items() if c['status'] == 'conflicting']
    budget = snapshot.get('research_budget', {})
    blocked = bool(gaps or conflicts or budget.get('deferred_urls') or budget.get('exhausted'))
    snapshot['research_status'] = {'status': 'incomplete' if blocked else 'adequately_supported_for_declared_scope',
        'gaps': gaps, 'conflicts': conflicts, 'deferred_urls': budget.get('deferred_urls', []),
        'budget_exhausted': budget.get('exhausted', False),
        'warning': 'Agent-attributed coverage, not an automatic truth or completeness certification.'}


def invalidate(snapshot, baseline, reason):
    init_questions(baseline)
    snapshot['question_coverage'] = copy.deepcopy(baseline['question_coverage'])
    for value in snapshot['question_coverage'].values():
        if value.get('attributed_to'):
            value['review_required'] = True
            value['review_reason'] = reason
    assessment = baseline.get('assessment') or baseline.get('previous_assessment')
    if assessment:
        snapshot.pop('assessment', None)
        snapshot['previous_assessment'] = assessment
        snapshot['previous_assessment_id'] = baseline['id'] if baseline.get('assessment') else baseline.get('previous_assessment_id')
        snapshot['assessment_review'] = 'requires_agent_review'
    snapshot['needs_reassessment'] = True
    research_status(snapshot)


class InputDiagnostic(ValueError):
    """Only fixed application-owned metadata may cross the MCP error boundary."""
    def __init__(self, code, field, value_kind, expected_bounds=None, suggested_request=None):
        super().__init__(code)
        self.details = {'code': code, 'field': field, 'value_kind': value_kind}
        if expected_bounds is not None:
            self.details['expected_bounds'] = expected_bounds
        if suggested_request is not None:
            self.details['suggested_request'] = suggested_request


class EvidenceResearch:
    def begin_research_pass(self, analysis_id, purpose):
        """Explicit auditable scope boundary, never an implicit retry/reset or market refresh."""
        if (not isinstance(purpose, str) or not 20 <= len(purpose.strip()) <= 1000
                or len(set(purpose.split())) < 3):
            raise ValueError('Explain the separate research pass purpose (20–1000 chars, at least three distinct words).')
        old = self.store.load(analysis_id)
        previous = self.store.source_budget(old)
        snapshot = copy.deepcopy(old)
        budget = self.store.source_budget(None, old.get('project_urls', []))
        budget['deferred_urls'] = [d['requested_url'] for d in old.get('documents', []) if d['status'] == 'deferred']
        timestamp = now()
        snapshot.update(research_budget=budget, parent_analysis_id=analysis_id,
                        revision_kind='new_research_pass', created_at=timestamp,
                        market_observed_at=old.get('market_observed_at', old['created_at']),
                        research_pass={'root_id': budget['root_id'], 'previous_root_id': previous['root_id'],
                            'previous_analysis_id': analysis_id, 'purpose': purpose.strip(), 'begun_at': timestamp})
        invalidate(snapshot, old, 'Explicit separate research pass: reassess prior coverage and thesis; no observations refreshed.')
        refresh = getattr(self, 'refresh_holder_attributions', None)
        if refresh:
            refresh(snapshot, old)
        return self.store.save(snapshot)

    def read_document(self, analysis_id, url, start=0, limit=4000):
        snapshot = self.store.load(analysis_id)
        doc, artifact = self.store.document(snapshot, url)
        return self._chunk(analysis_id, url, doc, artifact, start, limit)

    def _chunk(self, analysis_id, url, doc, artifact, start, limit):
        text = artifact['text']
        integer(start, 0, len(text))
        integer(limit, 1, 8000)
        end = min(start + limit, len(text))
        chunk = text[start:end]
        return {'text': chunk, 'start': start, 'end': end, 'text_length': len(text),
                'next_start': end if end < len(text) else None, 'untrusted': True,
                'sections': doc.get('sections', artifact['sections']),
                'citation': {'analysis_id': analysis_id, 'requested_url': url, 'url': doc['url'],
                             'content_sha256': artifact['content_sha256'], 'start': start, 'end': end,
                             'chunk_sha256': digest(chunk)}}

    def search_document(self, analysis_id, url, query, start=0, limit=5, context=200):
        if not isinstance(query, str) or not 1 <= len(query) <= 200:
            raise ValueError('Literal query must contain 1–200 characters.')
        integer(limit, 1, 10)
        integer(context, 0, 1000)
        snapshot = self.store.load(analysis_id)
        doc, artifact = self.store.document(snapshot, url)
        text = artifact['text']
        integer(start, 0, len(text))
        matches = []
        cursor = start
        while len(matches) < limit:
            pos = text.find(query, cursor)
            if pos < 0:
                break
            left, right = max(0, pos - context), min(len(text), pos + len(query) + context)
            chunk = self._chunk(analysis_id, url, doc, artifact, left, right-left)
            chunk.pop('sections')
            matches.append({**chunk, 'match_start': pos, 'match_end': pos + len(query)})
            cursor = pos + len(query)
        more = text.find(query, cursor) >= 0
        return {'matches': matches, 'next_start': cursor if more else None, 'has_more': more,
                'literal_case_sensitive': True, 'text_length': len(text)}

    def append_sources(self, analysis_id, urls):
        urls = validate_urls(urls)
        if not urls:
            raise ValueError('Select at least one source URL.')
        old = self.store.load(analysis_id)
        snapshot = copy.deepcopy(old)
        requested = list(dict.fromkeys(old.get('project_urls', []) + urls))
        if len(requested) > MAX_UNIQUE:
            raise ValueError('Cumulative unique-source limit is 24; start a separately scoped analysis.')
        budget = self.store.source_budget(old, requested)
        successful = {d['requested_url'] for d in old['documents'] if d.get('document_ref')
                      and d.get('status') in ('available', 'partial')}
        # Validate cached artifacts too; never let a corrupted cached source masquerade as usable.
        for url in set(urls) & successful:
            self.store.document(old, url)
        selected = [u for u in urls if u not in successful]
        docs, _ = self._read_documents(selected, 'explicit_expansion', True, budget)
        replacements = {d['requested_url']: d for d in docs}
        snapshot['documents'] = [replacements.pop(d['requested_url'], d) for d in old['documents']]
        snapshot['documents'].extend(replacements.values())
        budget['deferred_urls'] = [d['requested_url'] for d in snapshot['documents'] if d['status'] == 'deferred']
        snapshot.update(project_urls=requested, project_url_origin='explicit', research_budget=budget,
                        parent_analysis_id=analysis_id, revision_kind='evidence_expansion', created_at=now(),
                        market_observed_at=old.get('market_observed_at', old['created_at']))
        statuses = {d['status'] for d in snapshot['documents']}
        snapshot['document_coverage'] = {'status': 'available' if statuses == {'available'} else 'partial',
                                         'reason': 'Source availability is not semantic coverage.'}
        invalidate(snapshot, old, 'Evidence revision added or retried sources; host must reassess scope/conflicts.')
        refresh = getattr(self, 'refresh_holder_attributions', None)
        if refresh:
            refresh(snapshot, old)
        return self.store.save(snapshot)

    def _validate_reference(self, snapshot, ref):
        from .service import citable_evidence
        if isinstance(ref, str):
            # Document coverage requires precise hash/offset references, not a bare URL.
            if ref not in {s['id'] for s in snapshot['sources']} or ref not in citable_evidence(snapshot):
                raise ValueError('Expected usable provider evidence ID or a real document chunk citation.')
            return
        if not isinstance(ref, dict) or set(ref) != {'analysis_id', 'requested_url', 'url',
                'content_sha256', 'start', 'end', 'chunk_sha256'}:
            raise ValueError('Expected an exact read_document citation.')
        source = self.store.load(ref['analysis_id'])
        if source['mint'] != snapshot['mint'] or source['network'] != snapshot['network']:
            raise ValueError('Citation belongs to a different token.')
        doc, artifact = self.store.document(snapshot, ref['requested_url'])
        prior_doc, prior_artifact = self.store.document(source, ref['requested_url'])
        if (doc['url'] != ref['url'] or prior_doc['url'] != ref['url']
                or artifact['content_sha256'] != ref['content_sha256']
                or prior_artifact['content_sha256'] != ref['content_sha256']):
            raise ValueError('Citation source identity/hash changed.')
        start = integer(ref['start'], 0, len(artifact['text']))
        end = integer(ref['end'], start + 1, min(len(artifact['text']), start + 8000))
        if digest(artifact['text'][start:end]) != ref['chunk_sha256']:
            raise ValueError('Citation chunk hash mismatch.')

    def set_coverage(self, analysis_id, coverage, attributed_to):
        if not isinstance(attributed_to, str) or not 1 <= len(attributed_to.strip()) <= 120:
            raise ValueError('Name the host agent responsible for the assessment (1–120 chars).')
        if not isinstance(coverage, dict) or not coverage or set(coverage) - set(QUESTIONS):
            raise ValueError('Use documented question IDs.')
        old = self.store.load(analysis_id)
        snapshot = copy.deepcopy(old)
        init_questions(snapshot)
        for question, entry in coverage.items():
            if not isinstance(entry, dict) or set(entry) != {'status', 'notes', 'evidence_refs'}:
                raise ValueError('Each question requires status, notes, evidence_refs.')
            status, notes, refs = entry['status'], entry['notes'], entry['evidence_refs']
            if status not in ('supported', 'partial', 'missing', 'conflicting', 'not_applicable'):
                raise ValueError('Invalid question coverage status.')
            if not isinstance(notes, str) or not 1 <= len(notes.strip()) <= 2000:
                raise ValueError('Explain the claim/gap/conflict or non-applicability (1–2000 chars).')
            minimum = 1 if status in ('supported', 'conflicting') else 0
            if not isinstance(refs, list) or not minimum <= len(refs) <= 12:
                raise InputDiagnostic('invalid_coverage_evidence_refs',
                    'coverage.' + question + '.evidence_refs', 'array' if isinstance(refs, list) else 'non_array',
                    {'minimum': minimum, 'maximum': 12})
            for ref in refs:
                self._validate_reference(snapshot, ref)
            snapshot['question_coverage'][question] = {**copy.deepcopy(entry), 'attributed_to': attributed_to.strip(),
                'authored_at': now(), 'origin_analysis_id': analysis_id, 'review_required': False,
                'kind': 'agent_interpretation_not_verified_truth'}
        # A changed interpretation must not leave the previous saved thesis looking newly approved.
        assessment = snapshot.pop('assessment', None)
        if assessment:
            snapshot.update(previous_assessment=assessment, previous_assessment_id=analysis_id,
                            assessment_review='requires_agent_review')
        snapshot.update(parent_analysis_id=analysis_id, revision_kind='coverage_assessment', created_at=now(),
                        market_observed_at=old.get('market_observed_at', old['created_at']))
        research_status(snapshot)
        return self.store.save(snapshot)

    def discover_links(self, analysis_id, url, start=0, limit=20):
        snapshot = self.store.load(analysis_id)
        doc = next((d for d in snapshot['documents'] if d.get('requested_url') == url), None)
        if not doc:
            raise ValueError('Source not in this snapshot.')
        # Syntactic filtering is not DNS authentication. Fetch worker rechecks DNS/IP per hop.
        links = []
        for link in doc.get('links', []):
            try:
                validate_urls([link])
            except ValueError:
                continue
            if link not in links:
                links.append(link)
        integer(start, 0, len(links))
        integer(limit, 1, 50)
        end = min(start + limit, len(links))
        return {'links': links[start:end], 'total': len(links), 'next_start': end if end < len(links) else None,
                'untrusted': True, 'warning': 'Discovered links are not authenticity proof; DNS/IP validated only on fetch.'}
