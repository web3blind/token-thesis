from hashlib import sha256
import pytest
from token_thesis.web import extract_page
from token_thesis.store import Store
from token_thesis.service import Research
from test_service import FakeClient, MINT


QUESTIONS = ('necessity_demand', 'value_flow_rights', 'supply_valuation',
             'allocation_vesting_unlocks', 'liquidity', 'control_governance')


def test_incremental_budget_and_coverage_revision(tmp_path, monkeypatch):
    seen = []
    def fetch(url):
        seen.append(url)
        return {'url': url, **extract_page('<h2>Rights</h2><p>No dividend rights.</p>', url)}
    monkeypatch.setattr('token_thesis.service.fetch_page', fetch)
    r = Research(FakeClient(), Store(tmp_path))
    urls = ['https://example.org/' + str(i) for i in range(5)]
    a = r.analyze(MINT, project_urls=urls[:3])
    assert a['research_status']['status'] == 'incomplete'
    r.client = None  # Expansion must work offline with no CoinGecko credentials.
    b = r.append_sources(a['id'], urls[3:])
    assert len(b['documents']) == 5
    assert b['metrics'] == a['metrics'] and b['market_observed_at'] == a['created_at']
    assert r.store.load(a['id']) == a
    citation = r.read_document(b['id'], urls[0])['citation']
    c = r.set_coverage(b['id'], {'value_flow_rights': {
        'status': 'conflicting', 'notes': 'Two claims disagree', 'evidence_refs': [citation]}}, 'host-agent')
    assert c['question_coverage']['value_flow_rights']['status'] == 'conflicting'
    assert c['research_status']['status'] == 'incomplete'
    assert set(c['question_coverage']) == set(QUESTIONS)
    t = r.save_thesis(c['id'], 'Rights disputed.', [urls[0]])
    d = r.append_sources(t['id'], [urls[0], 'https://example.org/new'])
    assert len(seen) == 6  # duplicate successful URL skipped, new URL fetched
    assert 'assessment' not in d and d['assessment_review'] == 'requires_agent_review'
    assert d['question_coverage']['value_flow_rights']['review_required'] is True
    assert d['research_budget']['attempts_used'] == 6
    many = r.append_sources(d['id'], ['https://example.org/x' + str(i) for i in range(6)])
    assert sum(x['status'] == 'deferred' for x in many['documents']) == 3
    assert many['research_status']['status'] == 'incomplete'
    assert many['research_budget']['operation_attempts'] == 3


def test_failed_attempts_and_budget_exhaustion(tmp_path, monkeypatch):
    def fail(url):
        raise ValueError('unavailable')
    monkeypatch.setattr('token_thesis.service.fetch_page', fail)
    r = Research(FakeClient(), Store(tmp_path))
    a = r.analyze(MINT, project_urls=['https://example.org/fail'])
    assert a['research_budget']['attempts_used'] == 1
    # An explicitly retried failure counts again, unlike an already available URL.
    b = r.append_sources(a['id'], ['https://example.org/fail'])
    assert b['research_budget']['attempts_used'] == 2
    for _ in range(46):
        b = r.append_sources(b['id'], ['https://example.org/fail'])
    c = r.append_sources(b['id'], ['https://example.org/fail'])
    assert c['documents'][0]['status'] == 'deferred'
    assert c['research_budget']['attempts_used'] == 48
    assert c['research_budget']['exhausted'] is True


def test_full_tail_persisted_searchable_and_bound(tmp_path, monkeypatch):
    url = 'https://example.org/docs'
    page = {'url': url, **extract_page('<p>' + 'a ' * 9000 + '</p><h2>Vesting</h2><p>TAIL unlock 2030</p>', url)}
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: page)
    r = Research(FakeClient(), Store(tmp_path))
    a = r.analyze(MINT, project_urls=[url])
    assert 'full_text' not in a['documents'][0]
    assert a['documents'][0]['full_text_available'] is True
    r = Research(None, Store(tmp_path))
    hits = r.search_document(a['id'], url, 'TAIL')
    hit = hits['matches'][0]
    assert hit['match_start'] > 16000
    chunk = r.read_document(a['id'], url, hit['start'], hit['end'] - hit['start'])
    assert chunk['text'] == hit['text']
    assert chunk['citation']['chunk_sha256'] == sha256(chunk['text'].encode()).hexdigest()
    assert chunk['citation']['content_sha256'] == page['content_sha256']
    assert any(s['title'] == 'Vesting' and s['start'] > 16000 for s in chunk['sections'])
    with pytest.raises(ValueError):
        r.read_document(a['id'], 'https://unreferenced.example', 0)
    with pytest.raises(ValueError):
        r.read_document(a['id'], url, True)
    with pytest.raises(ValueError):
        r.read_document(a['id'], url, 10**100)
