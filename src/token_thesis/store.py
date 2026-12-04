"""Atomic JSON state index + immutable per-analysis snapshots. POSIX locking."""
from contextlib import contextmanager
import copy
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from uuid import uuid4


from .documents import DocumentStore, durable_directory, sync_directory

# 24 URLs x 2048 characters x up to 12 JSON escape bytes, plus fixed schema.
MAX_LEDGER_BYTES = 640_000


class Store(DocumentStore):
    def __init__(self, directory):
        self.root = Path(directory).expanduser().resolve()
        durable_directory(self.root)
        durable_directory(self.root / 'snapshots')

    @contextmanager
    def lock(self):
        with (self.root / '.lock').open('a') as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def index(self):
        p = self.root / 'state.json'
        d = json.loads(p.read_text()) if p.exists() else {'schema_version': 1, 'analyses': []}
        if d.get('schema_version') != 1 or not isinstance(d.get('analyses'), list):
            raise ValueError('Unsupported or damaged state file; refusing to overwrite it.')
        return d

    def _budget_path(self, root_id):
        if not isinstance(root_id, str) or not re.fullmatch('[a-f0-9]{32}', root_id):
            raise ValueError('Invalid research budget root ID.')
        return self.root / ('budget-' + root_id + '.json')

    def _write_budget(self, ledger):
        path = self._budget_path(ledger['root_id'])
        fd, tmp = tempfile.mkstemp(prefix='.budget-', dir=self.root)
        try:
            with os.fdopen(fd, 'w') as f:
                json.dump(ledger, f, allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            sync_directory(self.root)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def _read_budget(self, root_id):
        path = self._budget_path(root_id)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_LEDGER_BYTES:
                raise ValueError('Invalid research budget ledger.')
            ledger = json.loads(f.read(MAX_LEDGER_BYTES + 1))
        from .evidence import validate_urls
        if (not isinstance(ledger, dict) or set(ledger) != {'schema_version', 'root_id', 'attempts_used', 'unique_urls'}
                or type(ledger['schema_version']) is not int or ledger['schema_version'] != 1
                or ledger['root_id'] != root_id or type(ledger['attempts_used']) is not int
                or not 0 <= ledger['attempts_used'] <= 48
                or validate_urls(ledger['unique_urls']) != ledger['unique_urls']):
            raise ValueError('Invalid research budget ledger.')
        return ledger

    def _legacy_budget(self, snapshot):
        # Bootstrap once from ALL indexed siblings, not just the caller's stale branch.
        # Bound corrupt/cyclic history; never migrate or rewrite old snapshots/index rows.
        rows = self.index()['analyses']
        if len(rows) > 10_000:
            raise ValueError('Legacy history exceeds bounded budget migration; operator review required.')
        membership = {row['id'] for row in rows}
        snapshots, metadata_bytes = {}, 0
        from .evidence import validate_urls
        for row in rows:
            identifier = row['id']
            if identifier in snapshots:
                continue
            item = self._load_indexed(identifier, membership)
            prior = item.get('research_budget', {})
            selected = validate_urls(prior.get('unique_urls', item.get('project_urls', [])))
            parent = item.get('parent_analysis_id')
            budget_root = prior.get('root_id')
            for reference in (parent, budget_root):
                if reference:
                    self._budget_path(reference)
            count = prior.get('attempts_used', len(item.get('documents', [])))
            charged = prior.get('operation_attempts', len(item.get('documents', [])))
            if type(count) is not int or count < 0:
                raise ValueError('Invalid legacy research budget.')
            chargeable = not parent or item.get('revision_kind') in ('recheck', 'evidence_expansion')
            if chargeable and (type(charged) is not int or charged < 0):
                raise ValueError('Invalid legacy operation budget.')
            # Bound retained strings even across unrelated roots; payloads are discarded
            # each iteration. Four bytes/character plus per-node overhead is conservative.
            metadata_bytes += 512 + 4 * sum(len(url) for url in selected)
            if metadata_bytes > 16 * 1024 * 1024:
                raise ValueError('Legacy lineage metadata exceeds bounded budget bootstrap; operator review required.')
            snapshots[identifier] = {
                'id': identifier, 'parent_analysis_id': parent,
                'research_budget': {'root_id': budget_root, 'unique_urls': selected,
                                    'attempts_used': min(48, count),
                                    'operation_attempts': min(48, charged) if chargeable else 0},
                'revision_kind': item.get('revision_kind') if item.get('revision_kind') in ('recheck', 'evidence_expansion') else None,
            }
            del item, prior
        def root(item):
            seen = set()
            while True:
                identifier = item['id']
                if identifier in seen or len(seen) > 1000:
                    raise ValueError('Invalid research lineage.')
                seen.add(identifier)
                budget_root = item.get('research_budget', {}).get('root_id')
                if budget_root:
                    return budget_root
                parent = item.get('parent_analysis_id')
                if not parent:
                    return identifier
                if parent not in snapshots:
                    raise ValueError('Missing research lineage ancestor.')
                item = snapshots[parent]
        root_id = root(snapshot)
        path = self._budget_path(root_id)
        if path.exists() or path.is_symlink():
            return self._read_budget(root_id)
        members = [s for s in snapshots.values() if root(s) == root_id]
        urls, attempts, highwater = [], 0, 0
        from .evidence import validate_urls
        for member in members:
            prior = member.get('research_budget', {})
            selected = validate_urls(prior.get('unique_urls', member.get('project_urls', [])))
            urls = list(dict.fromkeys(urls + selected))
            count = prior.get('attempts_used', len(member.get('documents', [])))
            if type(count) is not int or count < 0:
                raise ValueError('Invalid legacy research budget.')
            highwater = max(highwater, count)
            if not member.get('parent_analysis_id') or member.get('revision_kind') in ('recheck', 'evidence_expansion'):
                charged = prior.get('operation_attempts', len(member.get('documents', [])))
                if type(charged) is not int or charged < 0:
                    raise ValueError('Invalid legacy operation budget.')
                attempts += charged
        if len(urls) > 24:
            raise ValueError('Legacy research scope exceeds 24 sources; operator review required.')
        return {'schema_version': 1, 'root_id': root_id,
                'attempts_used': min(48, max(attempts, highwater)), 'unique_urls': urls}

    def source_budget(self, snapshot=None, requested=()):
        from .evidence import initial_budget, validate_urls
        requested = validate_urls(list(requested))
        with self.lock():
            if snapshot is None:
                ledger = {'schema_version': 1, 'root_id': uuid4().hex, 'attempts_used': 0, 'unique_urls': []}
            elif snapshot.get('research_budget', {}).get('root_id'):
                ledger = self._read_budget(snapshot['research_budget']['root_id'])
            else:
                ledger = self._legacy_budget(snapshot)
            # Imported higher counters can only tighten the ledger, never reset it.
            prior = (snapshot or {}).get('research_budget', {})
            count = prior.get('attempts_used', 0)
            if type(count) is not int or not 0 <= count <= 48:
                raise ValueError('Invalid source attempt counter.')
            ledger['attempts_used'] = max(ledger['attempts_used'], count)
            urls = list(dict.fromkeys(ledger['unique_urls'] + requested))
            if len(urls) > 24:
                raise ValueError('Cumulative unique-source limit is 24; start a separately scoped analysis/pass.')
            ledger['unique_urls'] = urls
            self._write_budget(ledger)
        return initial_budget({'research_budget': ledger})

    def reserve_source(self, budget, url):
        # A durable reservation precedes every network attempt; failures/interruption never refund.
        with self.lock():
            ledger = self._read_budget(budget['root_id'])
            allowed = (ledger['attempts_used'] < 48 and url in ledger['unique_urls']
                       and budget['operation_attempts'] < 3)
            if allowed:
                ledger['attempts_used'] += 1
                self._write_budget(ledger)
                budget['operation_attempts'] += 1
            budget.update(ledger)
            budget['exhausted'] = ledger['attempts_used'] >= 48 or len(ledger['unique_urls']) >= 24
            return allowed

    def save(self, data):
        result = copy.deepcopy(data)
        result['id'] = uuid4().hex
        comparison = result.get('comparison')
        if comparison is not None and comparison.get('current_id') is None:
            comparison['current_id'] = result['id']
        with self.lock():
            budget = result.get('research_budget', {})
            if budget.get('root_id'):
                ledger = self._read_budget(budget['root_id'])
                count = budget.get('attempts_used')
                if type(count) is not int or not 0 <= count <= 48:
                    raise ValueError('Invalid source attempt counter.')
                if count > ledger['attempts_used']:
                    ledger['attempts_used'] = count
                    self._write_budget(ledger)
                budget.update(ledger)
                budget['exhausted'] = ledger['attempts_used'] >= 48 or len(ledger['unique_urls']) >= 24
                from .evidence import research_status
                research_status(result)
            encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
            index = self.index()
            p = self.root / 'snapshots' / (result['id'] + '.json')
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                with os.fdopen(fd, 'w') as f:
                    f.write(encoded)
                    f.flush()
                    os.fsync(f.fileno())
                sync_directory(self.root / 'snapshots')
                index['analyses'].append({k: result.get(k) for k in ('id', 'mint', 'network', 'created_at', 'name', 'symbol')})
                fd, tmp = tempfile.mkstemp(prefix='.state-', dir=self.root)
                try:
                    with os.fdopen(fd, 'w') as f:
                        json.dump(index, f, ensure_ascii=False, allow_nan=False, indent=2)
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(tmp, self.root / 'state.json')
                    sync_directory(self.root)
                except BaseException:
                    Path(tmp).unlink(missing_ok=True)
                    raise
            except BaseException:
                # If replacement committed before an interruption, retain the indexed snapshot.
                if not any(row['id'] == result['id'] for row in self.index()['analyses']):
                    p.unlink(missing_ok=True)
                raise
        return result

    def load(self, identifier):
        return self._load_indexed(identifier)

    def _load_indexed(self, identifier, membership=None):
        if not isinstance(identifier, str) or not re.fullmatch('[a-f0-9]{32}', identifier):
            raise ValueError('Expected an analysis ID returned by list_analyses.')
        p = self.root / 'snapshots' / (identifier + '.json')
        if (not p.is_file() or p.is_symlink()
                or (identifier not in membership if membership is not None else
                    not any(row['id'] == identifier for row in self.index()['analyses']))):
            raise ValueError('Analysis not found.')
        d = json.loads(p.read_text())
        if d.get('schema_version') != 1 or d.get('id') != identifier:
            raise ValueError('Invalid snapshot schema or ID.')
        return d

    def list(self, limit=20):
        if not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError('limit must be between 1 and 100.')
        with self.lock():
            return list(reversed(self.index()['analyses']))[:limit]
