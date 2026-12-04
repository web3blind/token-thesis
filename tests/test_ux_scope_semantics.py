"""Explanation metadata must not turn a legacy observation into a market change."""
from copy import deepcopy
from token_thesis.investor_evidence import market_tickers, semantic_investor
from test_investor import ticker


def test_liquidity_scope_annotation_is_not_a_semantic_market_delta():
    summary, details = market_tickers({'tickers': [ticker()]}, 'synthetic')
    current = {'investor_evidence': {'markets': summary}, 'investor_details': {'market_tickers': details}}
    legacy = deepcopy(current)
    legacy['investor_details']['market_tickers']['rows'][0]['normalized'].pop('liquidity_adequacy', None)
    legacy['investor_details']['market_tickers']['rows'][0].pop('usable_scope', None)
    legacy['investor_evidence']['markets'].pop('usable_scope', None)
    assert semantic_investor(current) == semantic_investor(legacy)
