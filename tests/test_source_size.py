"""Synthetic reader regressions; no network or private project documents."""
import io
import json
import sys
import pytest
from token_thesis import web


class SourceResponse(io.BytesIO):
    status = 200
    def getheader(self, name, default=None):
        return {'Content-Type': 'text/html'}.get(name, default)


class Connection:
    def __init__(self, body):
        self.response = SourceResponse(body)
        self.closed = False
        self.headers = None
    def request(self, method, path, headers):
        self.headers = headers
    def getresponse(self):
        return self.response
    def close(self):
        self.closed = True


def install_source(monkeypatch, body):
    conn = Connection(body)
    monkeypatch.setattr(web, 'safe_target', lambda url: ('example.org', '8.8.8.8', '/'))
    monkeypatch.setattr(web, 'PinnedHTTPS', lambda *args: conn)
    return conn


def test_modern_project_page_bigger_than_old_limit(monkeypatch):
    body = b'<p>No dividend rights.</p><!--' + b'x' * 1_300_000 + b'-->'
    conn = install_source(monkeypatch, body)
    page = web._fetch_page('https://example.org')
    assert page['text'] == 'No dividend rights.'
    assert page['untrusted'] and conn.closed
    assert conn.headers['Accept-Encoding'] == 'identity'
    assert not any('key' in k.lower() for k in conn.headers)


def test_exact_new_limit_is_accepted_and_one_extra_byte_is_rejected(monkeypatch):
    assert web.MAX_BYTES == 2_000_000
    prefix = b'<p>Evidence</p><!--'
    body = prefix + b'x' * (web.MAX_BYTES - len(prefix) - 3) + b'-->'
    conn = install_source(monkeypatch, body)
    assert web._fetch_page('https://example.org')['text'] == 'Evidence'
    assert conn.closed
    conn = install_source(monkeypatch, body + b'x')
    with pytest.raises(ValueError) as error:
        web._fetch_page('https://example.org')
    assert error.value.reason == 'source_too_large'
    assert conn.closed and conn.response.tell() == web.MAX_BYTES + 1


def test_safe_oversize_reason_survives_worker_protocol(monkeypatch):
    result = json.dumps({'error_code': 'source_too_large', 'error': 'UNTRUSTED_SENTINEL'})
    monkeypatch.setattr(web, '_worker_command', lambda: [sys.executable, '-c', 'print('+repr(result)+')'])
    with pytest.raises(ValueError) as error:
        web.fetch_page('https://example.org')
    assert error.value.reason == 'source_too_large'
    assert '2000000' in str(error.value)
    assert 'UNTRUSTED_SENTINEL' not in str(error.value)


def test_unrecognized_worker_error_is_not_echoed(monkeypatch):
    result = json.dumps({'error_code': 'not_trusted', 'error': 'UNTRUSTED_SENTINEL'})
    monkeypatch.setattr(web, '_worker_command', lambda: [sys.executable, '-c', 'print('+repr(result)+')'])
    with pytest.raises(ValueError) as error:
        web.fetch_page('https://example.org')
    assert 'UNTRUSTED_SENTINEL' not in str(error.value)


def test_oversize_document_reason_is_persisted(tmp_path, monkeypatch):
    from test_service import research, MINT
    def fail(url):
        raise web.SourceTooLarge()
    monkeypatch.setattr('token_thesis.service.fetch_page', fail)
    service = research(tmp_path)
    snapshot = service.analyze(MINT, project_urls=['https://example.org'])
    reopened = service.store.load(snapshot['id'])
    assert reopened['documents'][0]['reason'] == 'source_too_large'
    assert reopened['documents'][0]['status'] == 'unavailable'
    assert reopened['document_coverage']['status'] == 'unavailable'


def test_standalone_mcp_source_tool_exposes_safe_size_code(tmp_path, monkeypatch):
    import asyncio
    from test_service import research
    from token_thesis.server import make_server
    def fail(url):
        raise web.SourceTooLarge()
    monkeypatch.setattr('token_thesis.server.fetch_page', fail)
    async def call():
        return await make_server(research(tmp_path)).call_tool('fetch_project_source', {'url':'https://example.org'})
    result = asyncio.run(call())
    encoded = json.dumps(result, default=lambda item: item.model_dump())
    assert 'source_too_large' in encoded and '2000000' in encoded
