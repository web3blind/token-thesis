"""Synthetic transport fixture: not a live CoinGecko server or demonstration."""
import sys
from test_service import FakeClient
from token_thesis.server import make_server
from token_thesis.service import Research
from token_thesis.store import Store
from token_thesis.solana_risk import _unavailable

make_server(Research(FakeClient(), Store(sys.argv[1]),
    control_probe=lambda mint: _unavailable(mint, 'synthetic_test_rpc_disabled'))).run(transport='stdio')
