"""Synthetic unit tests never perform the default public-RPC mint probe.

Live MCP acceptance is a separate explicit harness. Subprocess fixtures inject
this same unavailable result explicitly because pytest fixtures do not cross
process boundaries. Probe/parser tests inject their own transport or subprocess.
"""
import pytest
from token_thesis.solana_risk import _unavailable


@pytest.fixture(autouse=True)
def no_implicit_live_risk_probe(monkeypatch):
    monkeypatch.setattr('token_thesis.risk_evidence.probe_mint_controls',
                        lambda mint: _unavailable(mint, 'synthetic_test_rpc_disabled'))
