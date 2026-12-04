import asyncio
import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from token_thesis.service import Research
from token_thesis.store import Store
from token_thesis.web import extract_page
from token_thesis.report import render, html_report
from test_service import FakeClient, MINT
from test_mcp import unpack

URL = 'https://example.org/docs'


def saved(tmp_path, monkeypatch):
    page = {'url': URL, **extract_page('<p>Repeated</p><h2>Repeated</h2><p>Кириллица 😀 rights</p>', URL)}
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: {**page, 'url': u})
    r = Research(FakeClient(), Store(tmp_path))
    return r, r.analyze(MINT, project_urls=[URL]), page


def test_concurrent_atomic_artifacts_and_snapshots(tmp_path):
    store = Store(tmp_path)
    page = extract_page('<h2>Rights</h2><p>unchanged evidence</p>', URL)
    def save(i):
        ref = Store(tmp_path).save_document(page)
        return Store(tmp_path).save({'schema_version': 1, 'document_ref': ref})
    with ThreadPoolExecutor(max_workers=4) as executor:
        snapshots = list(executor.map(save, range(16)))
    assert len({s['id'] for s in snapshots}) == 16
    assert len(store.list()) == 16
    assert len(list((tmp_path / 'documents').glob('*.json'))) == 1
    assert not list((tmp_path / 'documents').glob('.document-*'))
    for snap in snapshots:
        assert store.load(snap['id']) == snap


@pytest.mark.parametrize('damage', ['hash', 'schema', 'section', 'symlink', 'directory', 'ref'])
def test_corruption_and_path_protection(tmp_path, monkeypatch, damage):
    r, a, page = saved(tmp_path, monkeypatch)
    artifact = tmp_path / 'documents' / (page['content_sha256'] + '.json')
    before = artifact.read_bytes()
    if damage == 'symlink':
        other = tmp_path / 'outside.json'; other.write_bytes(before)
        artifact.unlink(); artifact.symlink_to(other)
    elif damage == 'directory':
        directory = tmp_path / 'documents'; directory.rename(tmp_path / 'elsewhere')
        directory.symlink_to(tmp_path / 'elsewhere', target_is_directory=True)
    elif damage == 'ref':
        a['documents'][0]['document_ref']['content_sha256'] = '../outside'
        a = r.store.save(a)
    else:
        obj = json.loads(before)
        if damage == 'hash': obj['text'] += 'tampered'
        if damage == 'schema': obj['schema_version'] = True
        if damage == 'section': obj['sections'][0]['start'] = 999999
        artifact.write_text(json.dumps(obj))
    with pytest.raises((ValueError, OSError)):
        r.read_document(a['id'], URL)
    with pytest.raises((ValueError, OSError)):
        r.append_sources(a['id'], [URL])
    if damage not in ('directory', 'ref'):
        assert artifact.read_bytes() != b''  # No overwrite/recovery of the corrupt artifact.


def test_bad_reader_document_not_published(tmp_path):
    store = Store(tmp_path)
    page = extract_page('<h2>Rights</h2>', URL)
    page['sections'][0]['start'] = True
    with pytest.raises(ValueError):
        store.save_document(page)
    assert not (tmp_path / 'documents').exists()


def test_legacy_excerpt_stays_offline_but_not_full_text(tmp_path, monkeypatch):
    r, a, page = saved(tmp_path, monkeypatch)
    doc = a['documents'][0]
    doc.pop('document_ref'); doc.pop('full_text_available')
    a.pop('question_coverage'); a.pop('research_budget'); a.pop('research_status')
    old = r.store.save(a)
    with pytest.raises(ValueError, match='Full text unavailable'):
        r.read_document(old['id'], URL)
    assert r.store.load(old['id']) == old
    expanded = r.append_sources(old['id'], [URL])
    assert expanded['documents'][0]['full_text_available']
    assert r.store.load(old['id']) == old
    assert r.read_document(expanded['id'], URL)['text'] == page['full_text']


def test_unicode_offsets_heading_identity_and_forged_citations(tmp_path, monkeypatch):
    r, a, page = saved(tmp_path, monkeypatch)
    read = r.read_document(a['id'], URL)
    assert read['sections'][0]['start'] == len('Repeated ')
    match = r.search_document(a['id'], URL, '😀', context=0)['matches'][0]
    assert match['text'] == '😀' and match['end'] - match['start'] == 1
    ref = match['citation']
    for field, invalid in [('start', True), ('end', 10**80), ('chunk_sha256', '0'*64),
                           ('requested_url', 'https://unknown.example'), ('url', 'https://forged.example')]:
        fake = {**ref, field: invalid}
        with pytest.raises(ValueError):
            r.set_coverage(a['id'], {'necessity_demand': {'status': 'supported', 'notes': 'claim', 'evidence_refs': [fake]}}, 'host')
    with pytest.raises(ValueError):
        r.set_coverage(a['id'], {'necessity_demand': {'status': 'supported', 'notes': 'claim', 'evidence_refs': [URL]}}, 'host')


@pytest.mark.parametrize('mode', ['changed', 'lost', 'unchanged', 'disabled'])
def test_recheck_marks_coverage_and_reasoning_for_review(tmp_path, monkeypatch, mode):
    r, a, page = saved(tmp_path, monkeypatch)
    ref = r.read_document(a['id'], URL)['citation']
    coverage = {q: {'status': 'supported', 'notes': 'Host reviewed declared question.', 'evidence_refs': [ref]}
                for q in a['question_coverage']}
    b = r.set_coverage(a['id'], coverage, 'host')
    assert b['research_status']['status'] == 'adequately_supported_for_declared_scope'
    b = r.save_thesis(b['id'], 'A bounded interpretation.', [ref])
    if mode == 'changed':
        monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: {'url': u, **extract_page('<p>Changed rights</p>', u)})
    if mode == 'lost':
        def fail(u): raise ValueError('lost')
        monkeypatch.setattr('token_thesis.service.fetch_page', fail)
    c = r.recheck(b['id'], fetch_sources=mode != 'disabled')['analysis']
    assert all(v['review_required'] for v in c['question_coverage'].values())
    assert c['research_status']['status'] == 'incomplete'
    assert c['needs_reassessment'] is True
    assert c['assessment_review'] == 'requires_agent_review' and 'assessment' not in c
    if mode in ('changed', 'lost', 'disabled'):
        assert c['comparison']['unavailable_assessment_refs'] == [ref]
        with pytest.raises(ValueError):
            r.set_coverage(c['id'], {'necessity_demand': coverage['necessity_demand']}, 'host')
    assert r.store.load(b['id']) == b


def test_reports_coverage_citations_and_inert_text(tmp_path, monkeypatch):
    r, a, page = saved(tmp_path, monkeypatch)
    ref = r.read_document(a['id'], URL)['citation']
    b = r.set_coverage(a['id'], {'value_flow_rights': {'status': 'conflicting',
        'notes': '<script>alert(1)</script>', 'evidence_refs': [ref]}}, 'host')
    md, html = render(b), html_report(b)
    assert 'conflicting' in md and 'incomplete' in md and 'Full extracted text stored immutably' in md
    assert ref['content_sha256'] in html and ref['chunk_sha256'] in html
    assert '<script>' not in html and 'alert' in html


def test_new_mcp_tools_real_stdio_and_cli_restart(tmp_path):
    async def run():
        params = StdioServerParameters(command=sys.executable,
            args=[str(Path(__file__).with_name('fixture_depth_mcp.py')), str(tmp_path)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listing = await session.list_tools()
                assert {'append_sources', 'read_document', 'search_document', 'discover_links', 'set_coverage'} <= {t.name for t in listing.tools}
                a = unpack(await session.call_tool('analyze_token', {'mint': MINT, 'project_urls': [URL]}))
                b = unpack(await session.call_tool('append_sources', {'analysis_id': a['id'],
                    'urls': ['https://example.org/' + str(i) for i in range(5)]}))
                assert len(b['documents']) == 6 and b['research_budget']['deferred_urls']
                b = unpack(await session.call_tool('append_sources', {'analysis_id': b['id'], 'urls': b['research_budget']['deferred_urls']}))
                assert len([d for d in b['documents'] if d.get('document_ref')]) == 6
                found = unpack(await session.call_tool('search_document', {'analysis_id': b['id'], 'url': URL, 'query': 'TAIL'}))
                hit = found['matches'][0]
                assert hit['match_start'] > 16000
                chunk = unpack(await session.call_tool('read_document', {'analysis_id': b['id'], 'url': URL, 'start': hit['start'], 'limit': hit['end'] - hit['start']}))
                assert chunk['citation'] == hit['citation']
                invalid = await session.call_tool('read_document', {'analysis_id': b['id'], 'url': URL, 'start': True})
                assert invalid.isError
                links = unpack(await session.call_tool('discover_links', {'analysis_id': b['id'], 'url': URL}))
                assert 'https://example.org/rights' in links['links']
                coverage = {'allocation_vesting_unlocks': {'status': 'partial', 'notes': 'Allocation unknown.', 'evidence_refs': [chunk['citation']]}}
                c = unpack(await session.call_tool('set_coverage', {'analysis_id': b['id'], 'coverage': coverage, 'attributed_to': 'test-host'}))
                t = unpack(await session.call_tool('save_thesis', {'analysis_id': c['id'], 'thesis': 'Unlocks remain unknown.', 'evidence_refs': [chunk['citation']]}))
                return t, chunk, coverage
    t, chunk, coverage = asyncio.run(run())
    def cli(*args):
        result = subprocess.run([sys.executable, '-m', 'token_thesis.cli', '--env-file', str(tmp_path / 'absent.env'),
            '--state-dir', str(tmp_path), *args], capture_output=True, text=True, timeout=15)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    hit = cli('search-document', t['id'], URL, 'TAIL')['matches'][0]
    assert hit['citation']['content_sha256'] == chunk['citation']['content_sha256']
    assert cli('read-document', t['id'], URL, '--start', str(hit['start']), '--limit', str(hit['end']-hit['start']))['text'] == hit['text']
    assert cli('discover-links', t['id'], URL)['links']
    f = tmp_path / 'coverage.json'; f.write_text(json.dumps(coverage))
    c = cli('set-coverage', t['id'], str(f), '--attributed-to', 'cli-host')
    # Already acquired URL: expansion works with no credentials or network in this new process.
    b = cli('append-sources', c['id'], '--source', URL)
    assert b['research_budget']['operation_attempts'] == 0
    # MCP is intentionally a compact manifest; CLI remains the exact saved snapshot.
    exact = cli('show', t['id'], '--format', 'json')
    assert exact == Store(tmp_path).load(t['id'])
    from token_thesis.server import compact_response
    assert compact_response(exact, tmp_path) == t
    assert 'text' in exact['documents'][0] and 'text' not in t['documents'][0]
