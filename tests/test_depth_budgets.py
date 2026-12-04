import copy
import pytest
from token_thesis.service import Research
from token_thesis.store import Store
from token_thesis.web import extract_page
from test_service import FakeClient, MINT

URL = 'https://example.org/doc'


def test_unique_limit_and_duplicate_attempt_accounting(tmp_path, monkeypatch):
    seen = []
    def fetch(url):
        seen.append(url)
        return {'url': url, **extract_page('<p>evidence</p>', url)}
    monkeypatch.setattr('token_thesis.service.fetch_page', fetch)
    r = Research(FakeClient(), Store(tmp_path))
    urls = ['https://example.org/' + str(i) for i in range(24)]
    a = r.analyze(MINT, project_urls=urls)
    assert len(seen) == 3 and len(a['research_budget']['deferred_urls']) == 21
    assert a['research_budget']['exhausted']
    # Declared scope has reached its unique limit, but already selected deferred URLs can be fetched.
    a = r.append_sources(a['id'], urls[3:6] * 2)
    assert len(seen) == 6 and a['research_budget']['attempts_used'] == 6
    assert a['research_budget']['operation_attempts'] == 3
    assert a['research_budget']['exhausted']
    b = r.append_sources(a['id'], urls[:2] * 4)
    assert len(seen) == 6 and b['research_budget']['exhausted']
    assert b['research_status']['status'] == 'incomplete'
    with pytest.raises(ValueError):
        r.append_sources(b['id'], ['https://example.org/overflow'])
    assert len(seen) == 6


def test_exhausted_budget_blocks_even_agent_supported_topics(tmp_path, monkeypatch):
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: {'url': u, **extract_page('evidence', u)})
    r = Research(FakeClient(), Store(tmp_path))
    a = r.analyze(MINT, project_urls=[URL])
    # Fixture of a persisted lineage at the documented cumulative limit, no real requests.
    a['research_budget']['attempts_used'] = 48
    a['research_budget']['exhausted'] = True
    a = r.store.save(a)
    coverage = {q: {'status': 'supported', 'notes': 'Host reviewed.', 'evidence_refs': ['token']}
                for q in a['question_coverage']}
    b = r.set_coverage(a['id'], coverage, 'host')
    assert b['research_status']['status'] == 'incomplete' and b['research_status']['budget_exhausted']
    c = r.recheck(b['id'])['analysis']
    assert c['research_budget']['operation_attempts'] == 0
    assert c['documents'][0]['status'] == 'deferred'


def test_literal_search_pagination_and_input_bounds(tmp_path, monkeypatch):
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: {'url': u, **extract_page('abc abc abc', u)})
    r = Research(FakeClient(), Store(tmp_path))
    a = r.analyze(MINT, project_urls=[URL])
    first = r.search_document(a['id'], URL, 'abc', limit=1, context=0)
    assert first['has_more'] and first['matches'][0]['match_start'] == 0
    second = r.search_document(a['id'], URL, 'abc', first['next_start'], limit=2)
    assert [m['match_start'] for m in second['matches']] == [4, 8]
    assert not second['has_more'] and second['next_start'] is None
    assert not r.search_document(a['id'], URL, 'ABC')['matches']
    for kw in [{'start': True}, {'start': 10**80}, {'limit': True}, {'limit': 11}, {'context': -1}, {'context': 1001}]:
        with pytest.raises(ValueError): r.search_document(a['id'], URL, 'abc', **kw)
    for query in ['', 'x'*201, True]:
        with pytest.raises(ValueError): r.search_document(a['id'], URL, query)
    for coverage in [{'unknown': {}}, {'liquidity': {'status': 'supported', 'notes': 'claim', 'evidence_refs': []}},
                     {'liquidity': {'status': 'unsupported', 'notes': 'claim', 'evidence_refs': []}},
                     {'liquidity': {'status': 'not_applicable', 'notes': '', 'evidence_refs': []}}]:
        with pytest.raises(ValueError): r.set_coverage(a['id'], coverage, 'host')


def test_redirect_identity_changes_invalidate_old_citation(tmp_path, monkeypatch):
    destination = ['https://example.org/final']
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: {'url': destination[0], **extract_page('same text', u)})
    r = Research(FakeClient(), Store(tmp_path))
    a = r.analyze(MINT, project_urls=[URL])
    ref = r.read_document(a['id'], URL)['citation']
    destination[0] = 'https://example.org/new-final'
    b = r.recheck(a['id'])['analysis']
    assert b['comparison']['documents_changed']
    with pytest.raises(ValueError):
        r.set_coverage(b['id'], {'necessity_demand': {'status': 'supported', 'notes': 'claim', 'evidence_refs': [ref]}}, 'host')


def test_discovered_links_are_bounded_and_not_authority(tmp_path, monkeypatch):
    page = extract_page('<a href="/relative">ok</a><a href="https://user:pass@example.org">bad</a>'
        '<a href="http://example.org">bad</a><a href="https://example.org/' + 'x'*3000 + '">large</a>', URL)
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: {'url': u, **page})
    r = Research(FakeClient(), Store(tmp_path))
    a = r.analyze(MINT, project_urls=[URL])
    links = r.discover_links(a['id'], URL, limit=1)
    assert links['links'] == ['https://example.org/relative'] and links['total'] == 1
    assert links['untrusted'] and links['next_start'] is None
    with pytest.raises(ValueError): r.discover_links(a['id'], URL, start=True)
