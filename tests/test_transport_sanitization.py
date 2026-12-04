import asyncio
import json
from pathlib import Path
import sys
import traceback

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from fixture_transport_sanitization import MARKER, client
from token_thesis import cli
from token_thesis.client import APIError
from token_thesis.store import Store

KINDS = ['BadStatusLine', 'LineTooLong', 'IncompleteRead']
MINT = 'So11111111111111111111111111111111111111112'


@pytest.mark.parametrize('kind', KINDS)
def test_protocol_parser_failures_are_generic_api_errors(kind):
    transport = client(kind)
    with pytest.raises(APIError) as caught:
        transport.get('/ping')
    error = caught.value
    assert error.status is None
    assert str(error) == 'CoinGecko request failed (network or response error)'
    assert error.__suppress_context__ and error.__cause__ is None
    assert MARKER not in ''.join(traceback.format_exception(error))
    assert transport.opener.calls == 1


@pytest.mark.parametrize('status, calls', [(401, 1), (403, 1), (404, 1), (429, 3), (503, 3)])
def test_http_status_errors_preserve_existing_retry_semantics(status, calls):
    from urllib.error import HTTPError
    from token_thesis.client import Client
    from fixture_transport_sanitization import KEY

    class StatusOpener:
        calls = 0

        def open(self, request, timeout):
            self.calls += 1
            raise HTTPError(request.full_url, status, MARKER, {'Retry-After': '1'}, None)

    opener = StatusOpener()
    delays = []
    with pytest.raises(APIError) as caught:
        Client(KEY, opener=opener, sleep=delays.append).get('/ping')
    assert caught.value.status == status
    assert opener.calls == calls and delays == [1] * (calls - 1)
    assert MARKER not in ''.join(traceback.format_exception(caught.value))


@pytest.mark.parametrize('kind', KINDS)
def test_actual_cli_rejects_protocol_errors_without_result(tmp_path, monkeypatch, capsys, kind):
    monkeypatch.setattr('token_thesis.service.Client.from_env', lambda *args: client(kind))
    monkeypatch.setattr(sys, 'argv', ['token-thesis', '--state-dir', str(tmp_path),
                                     'analyze', MINT, '--no-web'])
    with pytest.raises(SystemExit) as caught:
        cli.main()
    assert caught.value.code == 1
    output = capsys.readouterr()
    assert output.out == ''
    assert 'Request failed.' in output.err
    assert 'Traceback' not in output.err and MARKER not in output.err
    assert not Store(tmp_path).list()


@pytest.mark.parametrize('kind', KINDS)
def test_actual_mcp_stdio_sanitizes_parser_errors(tmp_path, kind):
    async def run():
        fixture = str(Path(__file__).with_name('fixture_transport_sanitization.py'))
        params = StdioServerParameters(command=sys.executable, args=[fixture, str(tmp_path), kind])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                for name, arguments in [('resolve_token', {'query': 'REVIEW'}),
                                        ('analyze_token', {'mint': MINT, 'fetch_sources': False})]:
                    result = await session.call_tool(name, arguments)
                    encoded = result.model_dump_json()
                    assert MARKER not in encoded and kind not in encoded
                    assert not result.isError
                    payload = json.loads(result.content[0].text)
                    assert 'error' in payload and 'CoinGecko' in payload['error']
                listing = await session.call_tool('list_analyses', {})
                assert json.loads(listing.content[0].text)['analyses'] == []
    asyncio.run(run())
    assert not Store(tmp_path).list()
