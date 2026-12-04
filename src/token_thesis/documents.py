"""Immutable content-addressed documents; no artifact reads without a snapshot binding."""
from hashlib import sha256
import json
import os
import re
import stat
from pathlib import Path
from uuid import uuid4

MAX_ARTIFACT_BYTES = 8_100_000


def digest(text):
    return sha256(text.encode('utf-8')).hexdigest()


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('Integer outside documented bounds.')
    return value


def validate_sections(sections, text):
    if not isinstance(sections, list) or len(sections) > 200:
        raise ValueError('Invalid sections.')
    for section in sections:
        if not isinstance(section, dict) or set(section) != {'title', 'start'}:
            raise ValueError('Invalid section schema.')
        start = integer(section['start'], 0, len(text))
        title = section['title']
        if not isinstance(title, str) or not 1 <= len(title) <= 200 or not text.startswith(title, start):
            raise ValueError('Invalid section offset.')


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def durable_directory(path):
    # Each newly created name needs its containing directory's barrier.
    if not path.exists():
        durable_directory(path.parent)
        path.mkdir(mode=0o700, exist_ok=True)
        sync_directory(path.parent)
    if path.is_symlink() or not path.is_dir():
        raise ValueError('Unsafe containing directory.')


def source_slots(snapshot):
    """Validate declared request identity even for legacy excerpt-only citations."""
    declared = snapshot.get('project_urls', [])
    documents = snapshot.get('documents', [])
    if (not isinstance(declared, list) or not all(isinstance(u, str) for u in declared)
            or len(set(declared)) != len(declared) or not isinstance(documents, list)):
        raise ValueError('Invalid declared source slots.')
    slots = []
    for entry in documents:
        if not isinstance(entry, dict) or entry.get('requested_url') not in declared:
            raise ValueError('Document source slot is not declared.')
        slots.append(entry['requested_url'])
    if len(set(slots)) != len(slots):
        raise ValueError('Duplicate document source slot.')
    return documents


class DocumentStore:
    root: Path
    def _document_dir(self):
        path = self.root / 'documents'
        durable_directory(path)
        return path

    def _artifact(self, content_hash, directory_fd=None):
        if directory_fd is None:
            fd = os.open(self._document_dir(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                return self._artifact(content_hash, fd)
            finally:
                os.close(fd)
        if not isinstance(content_hash, str) or not re.fullmatch('[a-f0-9]{64}', content_hash):
            raise ValueError('Invalid content hash.')
        fd = os.open(content_hash + '.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
        with os.fdopen(fd, 'rb') as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_ARTIFACT_BYTES:
                raise ValueError('Invalid document artifact.')
            raw = f.read(MAX_ARTIFACT_BYTES + 1)
        try:
            obj = json.loads(raw)
            text = obj['text']
            if (type(obj['schema_version']) is not int or obj['schema_version'] != 1 or not isinstance(text, str)
                    or not 1 <= len(text) <= 2_000_000 or obj['content_sha256'] != content_hash
                    or digest(text) != content_hash or type(obj['text_length']) is not int
                    or obj['text_length'] != len(text)):
                raise ValueError('Invalid document content/hash/schema.')
            validate_sections(obj['sections'], text)
        except (KeyError, TypeError, UnicodeError) as error:
            raise ValueError('Invalid document schema.') from error
        return obj

    def save_document(self, page):
        text = page['full_text']
        if not isinstance(text, str) or not 1 <= len(text) <= 2_000_000:
            raise ValueError('Invalid full document text.')
        validate_sections(page.get('sections', []), text)
        content_hash = digest(text)
        if page.get('content_sha256') != content_hash or page.get('text_length') != len(text):
            raise ValueError('Reader content hash/length mismatch.')
        obj = {'schema_version': 1, 'content_sha256': content_hash, 'text_length': len(text),
               'text': text, 'sections': page.get('sections', [])}
        raw = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(raw) > MAX_ARTIFACT_BYTES:
            raise ValueError('Document artifact exceeds bound.')
        dfd = os.open(self._document_dir(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        target = content_hash + '.json'
        tmp = '.document-' + uuid4().hex
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            # Hard-link publication is atomic and never replaces an existing artifact.
            try:
                os.link(tmp, target, src_dir_fd=dfd, dst_dir_fd=dfd, follow_symlinks=False)
            except FileExistsError:
                pass
            self._artifact(content_hash, dfd)
            os.fsync(dfd)
            sync_directory(self.root)
        finally:
            try:
                os.unlink(tmp, dir_fd=dfd)
            finally:
                os.close(dfd)
        return {'content_sha256': content_hash, 'text_length': len(text), 'schema_version': 1}

    def document(self, snapshot, url):
        if not isinstance(url, str) or len(url) > 2048:
            raise ValueError('Invalid document URL.')
        documents = source_slots(snapshot)
        doc = next((d for d in documents if d['requested_url'] == url), None)
        if not doc or doc.get('status') not in ('available', 'partial') or not doc.get('document_ref'):
            raise ValueError('Full text unavailable: use a new evidence revision; legacy excerpts are not full documents.')
        ref = doc['document_ref']
        if not isinstance(ref, dict) or set(ref) != {'schema_version', 'content_sha256', 'text_length'}:
            raise ValueError('Invalid document reference schema.')
        obj = self._artifact(ref.get('content_sha256'))
        if (type(ref.get('schema_version')) is not int or ref.get('schema_version') != 1
                or type(ref.get('text_length')) is not int or ref.get('text_length') != obj['text_length']
                or doc.get('content_sha256') != obj['content_sha256']
                or type(doc.get('text_length')) is not int or doc['text_length'] != obj['text_length']):
            raise ValueError('Document reference mismatch.')
        validate_sections(doc.get('sections', obj['sections']), obj['text'])
        return doc, obj
