"""Independent depth-review regressions; synthetic sources and temporary state only."""
import asyncio
import copy
import errno
import json
import os
from pathlib import Path
import sys
import stat
import pytest
from concurrent.futures import ProcessPoolExecutor
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from token_thesis.service import Research
from token_thesis.store import Store
from token_thesis.web import extract_page
from test_service import FakeClient, MINT
from test_mcp import unpack

URL = 'https://example.org/doc'


def trace_sync(monkeypatch, fail_directory=None):
    events = []
    original_sync, original_replace = os.fsync, os.replace
    def sync(fd):
        path = Path(os.readlink('/proc/self/fd/' + str(fd)))
        directory = stat.S_ISDIR(os.fstat(fd).st_mode)
        events.append(('dir' if directory else 'file', path.name))
        if directory and path.name == fail_directory:
            raise OSError(errno.EIO, 'injected directory barrier failure')
        return original_sync(fd)
    def replace(src, dst):
        events.append(('replace', Path(dst).name))
        return original_replace(src, dst)
    monkeypatch.setattr(os, 'fsync', sync)
    monkeypatch.setattr(os, 'replace', replace)
    return events


def test_real_fd_durability_order(tmp_path, monkeypatch):
    store = Store(tmp_path)
    events = trace_sync(monkeypatch)
    store.save_document(extract_page('durable evidence', URL))
    a = store.save({'schema_version': 1})
    snapshot = events.index(('file', a['id'] + '.json'))
    snapshot_dir = events.index(('dir', 'snapshots'), snapshot)
    index_file = next(i for i, e in enumerate(events) if e[0] == 'file' and e[1].startswith('.state-'))
    rename = events.index(('replace', 'state.json'))
    assert snapshot < snapshot_dir < index_file < rename
    assert ('dir', tmp_path.name) in events[rename + 1:]
    document_dir = events.index(('dir', 'documents'))
    assert ('dir', tmp_path.name) in events[document_dir + 1:snapshot]


@pytest.mark.parametrize('which', ['snapshots', 'root'])
def test_directory_eio_never_acknowledges_partial_commit(tmp_path, monkeypatch, which):
    store = Store(tmp_path)
    first = store.save({'schema_version': 1})
    with monkeypatch.context() as m:
        events = trace_sync(m, 'snapshots' if which == 'snapshots' else tmp_path.name)
        with pytest.raises(OSError, match='injected'):
            store.save({'schema_version': 1})
    reopened = Store(tmp_path)
    rows = reopened.index()['analyses']
    assert reopened.load(first['id']) == first
    if which == 'snapshots':
        assert len(rows) == 1 and ('replace', 'state.json') not in events
    else:
        assert len(rows) == 2  # rename may have committed; never remove its referenced file.
    for row in rows: assert reopened.load(row['id'])['id'] == row['id']



def branch_worker(args):
    root, identifier, kind = args
    import token_thesis.service as module
    def fail(url):
        # Independent process records actual network-boundary invocation.
        with open(Path(root) / 'attempts.log', 'a') as f: f.write('fetch\n')
        raise ValueError('synthetic unavailable')
    module.fetch_page = fail
    r = Research(FakeClient(), Store(root))
    return (r.recheck(identifier)['analysis'] if kind == 'recheck'
            else r.append_sources(identifier, [URL]))


def test_root_budget_shared_across_ancestors_and_processes(tmp_path, monkeypatch):
    def fail(url):
        with (tmp_path / 'attempts.log').open('a') as f: f.write('fetch\n')
        raise ValueError('synthetic unavailable')
    monkeypatch.setattr('token_thesis.service.fetch_page', fail)
    r = Research(FakeClient(), Store(tmp_path))
    a = r.analyze(MINT, project_urls=[URL])
    with ProcessPoolExecutor(max_workers=4) as executor:
        revisions = list(executor.map(branch_worker,
            [(str(tmp_path), a['id'], 'recheck' if i % 2 else 'append') for i in range(52)]))
    assert len((tmp_path / 'attempts.log').read_text().splitlines()) == 48
    b = r.append_sources(a['id'], [URL])
    assert b['research_budget']['attempts_used'] == 48
    assert b['research_budget']['operation_attempts'] == 0
    assert b['documents'][0]['status'] == 'deferred'
    assert b['research_budget']['exhausted']
    c = r.analyze(MINT, project_urls=[URL])
    assert c['research_budget']['attempts_used'] == 1
    assert r.store.load(a['id']) == a


def test_interrupted_attempt_reserved_before_fetch_without_lock(tmp_path, monkeypatch):
    r, a = study(tmp_path, monkeypatch)
    def interrupt(url):
        # A separate Store can acquire the lock while network work is running.
        with Store(tmp_path).lock(): pass
        raise KeyboardInterrupt('interrupted synthetic attempt')
    monkeypatch.setattr('token_thesis.service.fetch_page', interrupt)
    with pytest.raises(KeyboardInterrupt): r.recheck(a['id'])
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: (_ for _ in ()).throw(ValueError('failed')))
    b = r.recheck(a['id'])['analysis']
    assert b['research_budget']['attempts_used'] == 3


def test_explicit_new_pass_after_exhaustion_preserves_prior_reasoning(tmp_path, monkeypatch):
    r, a = study(tmp_path, monkeypatch)
    ref = r.read_document(a['id'], URL)['citation']
    a = r.set_coverage(a['id'], {'value_flow_rights': {
        'status': 'supported', 'notes': 'reviewed', 'evidence_refs': [ref]}}, 'host')
    a = r.save_thesis(a['id'], 'prior economic reasoning', [ref])
    a['research_budget']['attempts_used'] = 48
    a = r.store.save(a)
    blocked = r.recheck(a['id'])['analysis']
    calls = []
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: calls.append(u))
    r.client = None  # pass operation must remain entirely offline
    for purpose in ['', 'short', ' ' * 50, 'x' * 1001]:
        with pytest.raises(ValueError): r.begin_research_pass(blocked['id'], purpose)
    b = r.begin_research_pass(blocked['id'], 'Quarterly reassessment of holder rights and project control.')
    assert calls == []
    assert b['market_observed_at'] == blocked['market_observed_at']
    assert b['parent_analysis_id'] == blocked['id']
    assert b['research_pass']['previous_root_id'] == a['research_budget']['root_id']
    assert b['research_budget']['root_id'] != a['research_budget']['root_id']
    assert b['research_budget']['attempts_used'] == 0
    assert b['previous_assessment']['text'] == 'prior economic reasoning'
    assert b['question_coverage']['value_flow_rights']['review_required']
    assert r.store.load(a['id']) == a
    r.client = FakeClient()
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: {
        'url': u, **extract_page('new observations', u)})
    c = r.recheck(b['id'])['analysis']
    assert c['research_budget']['attempts_used'] == 1
    assert r.recheck(a['id'])['analysis']['research_budget']['operation_attempts'] == 0


@pytest.mark.parametrize('damage', ['invalid_json', 'bool_count', 'negative', 'symlink', 'missing', 'root_path'])
def test_bad_ledger_fails_closed_before_source_fetch(tmp_path, monkeypatch, damage):
    r, a = study(tmp_path, monkeypatch)
    path = tmp_path / ('budget-' + a['research_budget']['root_id'] + '.json')
    if damage == 'invalid_json': path.write_text('{')
    elif damage == 'missing': path.unlink()
    elif damage == 'symlink':
        target = tmp_path / 'outside.json'; target.write_bytes(path.read_bytes())
        path.unlink(); path.symlink_to(target)
    elif damage == 'root_path':
        a['research_budget']['root_id'] = '../outside'
        (tmp_path / 'snapshots' / (a['id'] + '.json')).write_text(json.dumps(a))
    else:
        obj = json.loads(path.read_text()); obj['attempts_used'] = True if damage == 'bool_count' else -1
        path.write_text(json.dumps(obj))
    def forbidden(u): pytest.fail('must not fetch with damaged ledger')
    monkeypatch.setattr('token_thesis.service.fetch_page', forbidden)
    with pytest.raises((ValueError, OSError)): r.recheck(a['id'])
    # Offline reads do not depend on network credentials or mutable ledger health.
    assert r.read_document(a['id'], URL)['text']


def test_legacy_siblings_bootstrap_shared_ledger_without_rewriting(tmp_path, monkeypatch):
    r, a = study(tmp_path, monkeypatch)
    a.pop('research_budget')
    root = r.store.save(a)
    siblings = []
    for i in range(3):
        sibling = copy.deepcopy(root)
        sibling.update(parent_analysis_id=root['id'], revision_kind='recheck')
        siblings.append(r.store.save(sibling))
    before = {s['id']: (tmp_path / 'snapshots' / (s['id'] + '.json')).read_bytes()
              for s in [root] + siblings}
    b = r.recheck(root['id'])['analysis']
    assert b['research_budget']['attempts_used'] == 5
    c = r.recheck(siblings[0]['id'])['analysis']
    assert c['research_budget']['attempts_used'] == 6
    for identifier, raw in before.items():
        assert (tmp_path / 'snapshots' / (identifier + '.json')).read_bytes() == raw


def test_shared_unique_scope_and_saved_budget_cannot_roll_back(tmp_path, monkeypatch):
    r, a = study(tmp_path, monkeypatch)
    urls = ['https://example.org/' + str(i) for i in range(23)]
    r.append_sources(a['id'], urls)
    b = r.save_thesis(a['id'], 'old ancestor reasoning', ['token'])
    assert len(b['research_budget']['unique_urls']) == 24
    assert b['research_budget']['attempts_used'] == 4
    assert b['research_budget']['exhausted']
    with pytest.raises(ValueError):
        r.append_sources(a['id'], ['https://example.org/overflow'])
    assert r.store.load(a['id']) == a




def test_real_stdio_all_snapshot_paths_are_compact_and_tails_readable(tmp_path):
    async def run():
        params = StdioServerParameters(command=sys.executable,
            args=[str(Path(__file__).with_name('fixture_depth_mcp.py')), str(tmp_path)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                sizes = []
                async def call(tool, args):
                    result = await session.call_tool(tool, args)
                    sizes.append({'tool': tool, 'serialized_characters': len(result.model_dump_json()),
                                  'structured_content': result.structuredContent is not None})
                    assert not result.isError
                    assert len(result.model_dump_json()) <= 128_000
                    body = unpack(result)
                    snapshot = body.get('analysis', body)
                    if 'documents' in snapshot:
                        assert all(not ({'text', 'full_text', 'sections', 'links'} & d.keys()) for d in snapshot['documents'])
                        assert snapshot['response_projection']['kind'] == 'compact_snapshot'
                    return body
                urls = ['https://example.org/doc' + str(i) for i in range(24)]
                a = await call('analyze_token', {'mint': MINT, 'project_urls': urls})
                for i in range(3, 24, 3):
                    a = await call('append_sources', {'analysis_id': a['id'], 'urls': urls[i:i+3]})
                found = await call('search_document', {'analysis_id': a['id'], 'url': urls[-1], 'query': 'TAIL'})
                hit = found['matches'][0]
                assert hit['match_start'] > 16000
                chunk = await call('read_document', {'analysis_id': a['id'], 'url': urls[-1],
                    'start': hit['start'], 'limit': hit['end'] - hit['start']})
                assert chunk['citation'] == hit['citation']
                a = await call('set_coverage', {'analysis_id': a['id'], 'attributed_to': 'host', 'coverage': {
                    'value_flow_rights': {'status': 'partial', 'notes': 'unknown rights', 'evidence_refs': [hit['citation']]}}})
                a = await call('save_thesis', {'analysis_id': a['id'], 'thesis': 'Rights remain uncertain.',
                    'evidence_refs': [hit['citation']]})
                await call('get_analysis', {'analysis_id': a['id']})
                recheck = await call('recheck_analysis', {'analysis_id': a['id']})
                b = await call('begin_research_pass', {'analysis_id': recheck['analysis']['id'],
                    'purpose': 'Periodic review of utility and control changes.'})
                await call('get_analysis', {'analysis_id': b['id']})
                exact = Store(tmp_path).load(a['id'])
                assert all(len(d['text']) == 16000 for d in exact['documents'])
                assert exact['assessment']['text'] == 'Rights remain uncertain.'
                print('MCP_WIRE_SIZES', json.dumps(sizes))
    asyncio.run(run())


def test_oversized_non_document_fields_return_typed_export_pointer(tmp_path):
    async def run():
        store = Store(tmp_path)
        a = store.save({'schema_version': 1, 'documents': [], 'metadata': {'description': '😀' * 100_000},
                        'metrics': {'important_fact': 42}, 'project_urls': []})
        params = StdioServerParameters(command=sys.executable,
            args=[str(Path(__file__).with_name('fixture_depth_mcp.py')), str(tmp_path)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool('get_analysis', {'analysis_id': a['id']})
                body = unpack(result)
                assert body['code'] == 'response_budget_exceeded'
                assert body['analysis_id'] == a['id']
                assert '--format json' in body['exact_cli_export_hint']
                assert len(result.model_dump_json()) <= 128_000
        assert store.load(a['id']) == a
    asyncio.run(run())


def test_maximum_valid_unicode_source_scope_round_trips_ledger(tmp_path):
    store = Store(tmp_path)
    urls = ['https://example.org/' + str(i) + '😀' * 2000 for i in range(24)]
    budget = store.source_budget(None, urls)
    recovered = store.source_budget({'research_budget': budget})
    assert recovered['unique_urls'] == urls
    assert store.reserve_source(recovered, urls[0])
    assert recovered['attempts_used'] == 1


def study(tmp_path, monkeypatch):
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: {
        'url': 'https://example.org/final', **extract_page('<h2>Rights</h2>evidence', u)})
    r = Research(FakeClient(), Store(tmp_path))
    return r, r.analyze(MINT, project_urls=[URL])


@pytest.mark.parametrize('damage', ['undeclared', 'duplicate', 'length', 'ref_schema'])
def test_corrupt_source_slots_reject_reads_search_and_claims(tmp_path, monkeypatch, damage):
    r, a = study(tmp_path, monkeypatch)
    ref = r.read_document(a['id'], URL)['citation']
    doc = a['documents'][0]
    url = URL
    if damage == 'undeclared':
        url = doc['requested_url'] = 'https://example.org/not-declared'
        ref['requested_url'] = url
    if damage == 'duplicate': a['documents'].append(copy.deepcopy(doc))
    if damage == 'length': doc['text_length'] += 1
    if damage == 'ref_schema': doc['document_ref']['schema_version'] = True
    p = tmp_path / 'snapshots' / (a['id'] + '.json')
    p.write_text(json.dumps(a))
    count = len(r.store.index()['analyses'])
    with pytest.raises(ValueError): r.read_document(a['id'], url)
    with pytest.raises(ValueError): r.search_document(a['id'], url, 'evidence')
    with pytest.raises(ValueError):
        r.set_coverage(a['id'], {'value_flow_rights': {
            'status': 'supported', 'notes': 'claim', 'evidence_refs': [ref]}}, 'host')
    with pytest.raises(ValueError): r.save_thesis(a['id'], 'claim', [ref])
    assert len(r.store.index()['analyses']) == count


def test_valid_redirect_and_old_fulltext_flag(tmp_path, monkeypatch):
    r, a = study(tmp_path, monkeypatch)
    a['documents'][0].pop('full_text_available')
    b = r.store.save(a)
    assert r.read_document(b['id'], URL)['citation']['url'] == 'https://example.org/final'
