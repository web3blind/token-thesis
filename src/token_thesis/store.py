"""Atomic JSON state index + immutable per-analysis snapshots. POSIX locking."""
from contextlib import contextmanager
import copy
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4


class Store:
    def __init__(self, directory):
        self.root = Path(directory).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        (self.root / 'snapshots').mkdir(exist_ok=True, mode=0o700)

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

    def save(self, data):
        result = copy.deepcopy(data)
        result['id'] = uuid4().hex
        comparison = result.get('comparison')
        if comparison is not None and comparison.get('current_id') is None:
            comparison['current_id'] = result['id']
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
        with self.lock():
            index = self.index()
            p = self.root / 'snapshots' / (result['id'] + '.json')
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                with os.fdopen(fd, 'w') as f:
                    f.write(encoded)
                    f.flush()
                    os.fsync(f.fileno())
                index['analyses'].append({k: result.get(k) for k in ('id', 'mint', 'network', 'created_at', 'name', 'symbol')})
                fd, tmp = tempfile.mkstemp(prefix='.state-', dir=self.root)
                try:
                    with os.fdopen(fd, 'w') as f:
                        json.dump(index, f, ensure_ascii=False, allow_nan=False, indent=2)
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(tmp, self.root / 'state.json')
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
        if not isinstance(identifier, str) or not re.fullmatch('[a-f0-9]{32}', identifier):
            raise ValueError('Expected an analysis ID returned by list_analyses.')
        p = self.root / 'snapshots' / (identifier + '.json')
        if (not p.is_file() or p.is_symlink()
                or not any(row['id'] == identifier for row in self.index()['analyses'])):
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
