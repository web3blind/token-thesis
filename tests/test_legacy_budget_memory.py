"""Legacy bootstrap must retain lineage metadata, not immutable source payloads."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from token_thesis.service import Research
from token_thesis.store import Store
from token_thesis.web import extract_page
from test_service import FakeClient, MINT


def test_ordinary_legacy_annotations_bootstrap_under_160_mib(tmp_path, monkeypatch):
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda u: {
        'url': u, **extract_page('ordinary source content ' * 900, u)})
    store = Store(tmp_path)
    research = Research(FakeClient(), store, control_probe=lambda m: {
        'status': 'unavailable', 'mint': m})
    urls = ['https://example.org/doc' + str(i) for i in range(3)]
    original = research.analyze(MINT, project_urls=urls)
    original.pop('research_budget')
    assert [len(d['text']) for d in original['documents']] == [16000] * 3
    root_id = 'a' * 32
    rows, hashes, total = [], {}, 0
    for i in range(3600):
        identifier = root_id if i == 0 else format(i, '032x')
        snapshot = dict(original, id=identifier)
        if i:
            snapshot.update(parent_analysis_id=root_id, revision_kind='saved_thesis',
                            assessment={'text': 'Ordinary thesis annotation.', 'evidence_refs': ['token']})
        raw = json.dumps(snapshot).encode()
        path = tmp_path / 'snapshots' / (identifier + '.json')
        path.write_bytes(raw)
        hashes[path.name] = hashlib.sha256(raw).hexdigest()
        total += len(raw)
        rows.append({k: snapshot.get(k) for k in ('id', 'mint', 'network', 'created_at', 'name', 'symbol')})
    index_bytes = json.dumps({'schema_version': 1, 'analyses': rows}).encode()
    (tmp_path / 'state.json').write_bytes(index_bytes)
    code = '''import json, resource, sys
from token_thesis.store import Store
resource.setrlimit(resource.RLIMIT_AS, (160*1024*1024, 160*1024*1024))
s = Store(sys.argv[1])
a = s.load(sys.argv[2])
budget = s.source_budget(a)
assert budget['attempts_used'] == 3
assert budget['unique_urls'] == json.loads(sys.argv[3])
# An interrupted reservation stays charged when a stale sibling is reopened.
assert s.reserve_source(budget, budget['unique_urls'][0])
reopened = Store(sys.argv[1]).source_budget(s.load(sys.argv[4]))
assert reopened['attempts_used'] == 4
print('BOOTSTRAP_OK', json.dumps(reopened, sort_keys=True), flush=True)
'''
    env = dict(os.environ)
    env.pop('COINGECKO_API_KEY', None)
    child = subprocess.run([sys.executable, '-c', code, str(tmp_path), root_id,
                            json.dumps(urls), format(3599, '032x')], env=env,
                           capture_output=True, text=True, timeout=90)
    print('LEGACY_ROWS', len(rows), 'SNAPSHOT_BYTES', total,
          'CHILD_ADDRESS_SPACE_CAP_MIB', 160, 'CHILD_EXIT', child.returncode,
          'CHILD_STDOUT', child.stdout.strip(), 'CHILD_STDERR', child.stderr.strip())
    assert child.returncode == 0, child.stderr
    assert 'BOOTSTRAP_OK' in child.stdout
    ledger = json.loads((tmp_path / ('budget-' + root_id + '.json')).read_text())
    assert ledger == {'schema_version': 1, 'root_id': root_id,
                      'attempts_used': 4, 'unique_urls': urls}
    assert (tmp_path / 'state.json').read_bytes() == index_bytes
    for name, digest in hashes.items():
        assert hashlib.sha256((tmp_path / 'snapshots' / name).read_bytes()).hexdigest() == digest
    print('UNCHANGED_LEGACY_SNAPSHOTS', len(hashes), 'UNCHANGED_INDEX', True)


def write_history(store, snapshots):
    for snapshot in snapshots:
        (store.root / 'snapshots' / (snapshot['id'] + '.json')).write_text(json.dumps(snapshot))
    (store.root / 'state.json').write_text(json.dumps({
        'schema_version': 1, 'analyses': [{'id': s['id']} for s in snapshots]}))


def test_legacy_metadata_admission_boundary_before_ledger_write(tmp_path):
    store = Store(tmp_path)
    urls = [('https://example.org/' + str(i).zfill(2)).ljust(2048, 'x') for i in range(24)]
    assert all(len(u) == 2048 for u in urls)
    node_bytes = 512 + 4 * sum(map(len, urls))
    allowed = (16 * 1024 * 1024) // node_bytes
    root = {'schema_version': 1, 'id': 'a' * 32, 'project_urls': urls, 'documents': []}
    snapshots = [root] + [dict(root, id=format(i, '032x'), parent_analysis_id=root['id'],
                               revision_kind='saved_thesis') for i in range(1, allowed)]
    write_history(store, snapshots)
    assert store._legacy_budget(root)['unique_urls'] == urls
    snapshots.append(dict(root, id='b' * 32, parent_analysis_id=root['id']))
    write_history(store, snapshots)
    with pytest.raises(ValueError, match='metadata.*operator review'):
        store.source_budget(root)
    assert not list(tmp_path.glob('budget-*.json'))
    assert store.load(root['id']) == root


@pytest.mark.parametrize('damage', ['cycle', 'missing_parent', 'too_deep', 'too_many',
                                    'schema', 'id', 'symlink'])
def test_compact_legacy_graph_keeps_fail_closed_checks(tmp_path, damage):
    store = Store(tmp_path)
    root = {'schema_version': 1, 'id': 'a' * 32, 'documents': [], 'project_urls': []}
    snapshots = [root]
    if damage == 'cycle':
        root['parent_analysis_id'] = root['id']
    elif damage == 'missing_parent':
        root['parent_analysis_id'] = 'b' * 32
    elif damage == 'too_deep':
        snapshots = [dict(root, id=format(i, '032x'), parent_analysis_id=format(i + 1, '032x'))
                     for i in range(1002)]
        snapshots[-1].pop('parent_analysis_id')
        root = snapshots[0]
    elif damage == 'too_many':
        snapshots = [root] * 10001
    write_history(store, snapshots)
    path = tmp_path / 'snapshots' / (root['id'] + '.json')
    if damage in ('schema', 'id'):
        changed = dict(root)
        changed['schema_version' if damage == 'schema' else 'id'] = 2 if damage == 'schema' else 'b' * 32
        path.write_text(json.dumps(changed))
    elif damage == 'symlink':
        target = tmp_path / 'outside.json'
        target.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(target)
    with pytest.raises(ValueError):
        store.source_budget(root)
    assert not list(tmp_path.glob('budget-*.json'))


def test_legacy_compact_graph_conservative_highwater_and_operation_sum(tmp_path):
    store = Store(tmp_path)
    url = 'https://example.org/doc'
    root = {'schema_version': 1, 'id': 'a' * 32, 'documents': [{}, {}, {}], 'project_urls': [url]}
    sibling = dict(root, id='b' * 32, parent_analysis_id=root['id'], revision_kind='recheck')
    annotation = dict(root, id='c' * 32, parent_analysis_id=sibling['id'], revision_kind='saved_thesis',
                      research_budget={'attempts_used': 17, 'unique_urls': [url]})
    unrelated = dict(root, id='d' * 32, documents=[{}] * 48)
    write_history(store, [root, sibling, annotation, unrelated])
    budget = store.source_budget(root)
    assert budget['attempts_used'] == 17
    assert budget['unique_urls'] == [url]
    assert store.source_budget(sibling)['attempts_used'] == 17
    # Enough actual legacy operations saturate the shared cap, not annotations.
    (tmp_path / ('budget-' + root['id'] + '.json')).unlink()
    extra = [dict(sibling, id=format(i, '032x')) for i in range(20)]
    write_history(store, [root, sibling, annotation, unrelated] + extra)
    assert store.source_budget(root)['attempts_used'] == 48
