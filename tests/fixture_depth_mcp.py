"""Deterministic stdio fixture: all network evidence below is synthetic."""
import sys
from test_service import FakeClient
import token_thesis.service as service
from token_thesis.web import extract_page
from token_thesis.server import make_server
from token_thesis.store import Store
from token_thesis.solana_risk import _unavailable


def synthetic_page(url):
    return {'url': url, **extract_page('<p>' + 'filler ' * 2600 + '</p><h2>Vesting</h2>'
        '<p>TAIL allocation unknown.</p><a href="/rights">Rights</a>', url)}


service.fetch_page = synthetic_page
make_server(service.Research(FakeClient(), Store(sys.argv[1]),
    control_probe=lambda mint: _unavailable(mint, 'synthetic_test_rpc_disabled'))).run(transport='stdio')
