"""Deterministic schema and epistemic boundaries; all values are synthetic."""
from copy import deepcopy
import pytest
from token_thesis.investor_evidence import holders_history, market_tickers, supply_diagnostics
from token_thesis.service import Research, citable_evidence, compare_evidence
from token_thesis.store import Store
from token_thesis.client import APIError
from test_investor import InvestorClient, ticker
from test_service import MINT, FakeClient


def history(points=None):
    return {'data': {'id': 'uuid', 'type': 'token_holders_snapshot', 'attributes': {
        'token_holders_list': points if points is not None else [['2026-01-01T00:00:00Z', 0], ['2026-01-02T00:00:00Z', 5]]}},
        'meta': {'token': {'address': MINT, 'coingecko_coin_id': 'synthetic'}}}


@pytest.mark.parametrize('point', [
    ['2026-01-01T00:00:00Z', True], ['2026-01-01T00:00:00Z', -1],
    ['2026-01-01T00:00:00Z', '20'], ['2026-01-01T00:00:00Z', 1.5],
    ['future', 1], ['2099-01-01T00:00:00Z', 1], ['2026-01-01T00:00:00', 1],
    ['2026-01-01T00:00:00+01:00', 1], None, ['x'], {}])
def test_invalid_holder_observation_cannot_create_trend(point):
    summary, details = holders_history(history([point]), MINT, 'synthetic')
    assert summary['status'] == 'unavailable'
    assert 'change_addresses' not in summary
    assert details['raw_points'] == [point]


def test_holder_identity_duplicates_zero_baseline_and_bounds():
    payload = history()
    summary, _ = holders_history(payload, MINT, 'synthetic')
    assert summary['change_addresses'] == 5 and summary['change_percent'] is None
    payload['data']['attributes']['token_holders_list'].append(['2026-01-01T00:00:00+00:00', 0])
    assert holders_history(payload, MINT, 'synthetic')[0]['point_count'] == 2
    payload['data']['attributes']['token_holders_list'].append(['2026-01-01T00:00:00Z', 9])
    assert holders_history(payload, MINT, 'synthetic')[0]['reason'] == 'conflicting_duplicates'
    for key, value in [('address', 'other'), ('coingecko_coin_id', 'other')]:
        bad = history(); bad['meta']['token'][key] = value
        assert holders_history(bad, MINT, 'synthetic')[0]['status'] == 'unavailable'
    summary, details = holders_history(history([['2026-01-01T00:00:00Z', 0]] * 401), MINT, 'synthetic')
    assert summary['status'] == 'unavailable' and details['truncated']
    assert len(details['raw_points']) == 400 and details['received_count'] == 401


@pytest.mark.parametrize('field,value', [
    ('is_stale', True), ('is_anomaly', True), ('is_stale', None), ('is_anomaly', 'false'),
    ('coin_id', None), ('coin_id', 'SYN'), ('cost_to_move_down_usd', -1),
    ('cost_to_move_up_usd', 'NaN'), ('bid_ask_spread_percentage', True),
    ('timestamp', '2099-01-01T00:00:00Z')])
def test_bad_market_rows_retained_but_excluded(field, value):
    row = ticker(); row[field] = value
    summary, details = market_tickers({'tickers': [row]}, 'synthetic')
    assert summary['usable_count'] == 0
    assert details['rows'][0]['raw'] == row
    assert details['rows'][0]['excluded_reasons']


def test_quote_side_depth_not_inverted_into_asset_sell_pressure():
    row = ticker(); row.update(coin_id='usd', target_coin_id='synthetic')
    summary, details = market_tickers({'tickers': [row]}, 'synthetic')
    market = summary['ranked_markets'][0]
    assert market['asset_side'] == 'quote' and market['base_sell_2pct_usd'] is None
    assert market['cost_to_move_up_usd'] == '120' and market['cost_to_move_down_usd'] == '80'
    assert details['rows'][0]['raw']['target_coin_id'] == 'synthetic'
    row['coin_id'] = 'synthetic'
    assert market_tickers({'tickers': [row]}, 'synthetic')[0]['usable_count'] == 0


@pytest.mark.parametrize('status', [401, 404, 429])
def test_optional_api_failure_retains_core_and_exact_provenance(tmp_path, status):
    class Missing(InvestorClient):
        def get(self, path, params=None):
            if path.endswith(('/holders_chart', '/tickers')):
                raise APIError(status)
            return super().get(path, params)
    a = Research(Missing(), Store(tmp_path), control_probe=lambda m: {}).analyze(MINT, fetch_sources=False)
    assert a['metrics']['price_usd']['value'] == '0.5'
    assert a['investor_evidence']['holders_history']['status'] == 'unavailable'
    assert a['investor_evidence']['markets']['status'] == 'unavailable'
    assert not {'holders_history', 'market_tickers'} & citable_evidence(a)
    assert {s['http_status'] for s in a['sources'] if s['id'] in ('holders_history', 'market_tickers')} == {status}


def test_unlisted_never_guesses_global_id(tmp_path):
    class Unlisted(FakeClient):
        def get(self, path, params=None):
            assert not path.endswith('/tickers')
            return super().get(path, params)
    a = Research(Unlisted(), Store(tmp_path), control_probe=lambda m: {}).analyze(MINT, fetch_sources=False)
    assert a['investor_evidence']['markets']['reason'] == 'no_verified_coin_id'
    assert a['metrics']['price_usd']['value'] == '0.5'


def test_unknown_wallet_anomaly_not_clean_and_supply_timestamp_not_price():
    breakdown = {'id': 'synthetic', 'supply_data': {'total_supply': '100'}, 'non_circulating_wallets': [{}]}
    s = supply_diagnostics(breakdown, {'last_updated': '2026-01-01T00:00:00Z'}, 'synthetic')
    assert s['unknown_anomaly_flag_count'] == 1 and s['supply_updated_at'] is None
    assert supply_diagnostics(breakdown, {}, 'other')['status'] == 'unavailable'


def test_investor_preserved_on_append_and_new_pass_without_api(tmp_path, monkeypatch):
    class Offline(InvestorClient):
        disabled = False
        def get(self, path, params=None):
            assert not self.disabled
            return super().get(path, params)
    client = Offline(); r = Research(client, Store(tmp_path), control_probe=lambda m: {})
    a = r.analyze(MINT, fetch_sources=False); client.disabled = True
    b = r.begin_research_pass(a['id'], 'A separate evidence investigation')
    assert b['investor_evidence'] == a['investor_evidence']
    assert b['investor_details'] == a['investor_details']
    assert b['market_observed_at'] == a['market_observed_at']
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda url: {'url': url, 'text': 'Synthetic public project claims.'})
    c = r.append_sources(a['id'], ['https://example.org/investor'])
    assert c['investor_details'] == a['investor_details']
    assert c['investor_evidence'] == a['investor_evidence']
    assert c['market_observed_at'] == a['market_observed_at']
    assert r.store.load(a['id']) == a


def test_supply_timestamp_only_does_not_create_economic_delta():
    a = {'supply_breakdown': {'id': 'synthetic', 'supply_data': {'total_supply': '100', 'last_updated': '2026-01-01T00:00:00Z'}}}
    b = deepcopy(a); b['supply_breakdown']['supply_data']['last_updated'] = '2026-01-02T00:00:00Z'
    assert not compare_evidence(a, b)['supply_breakdown']


def test_market_summary_does_not_repeat_unbounded_provider_fields():
    row = ticker(); row['market']['logo'] = 'x' * 200000
    row['market']['name'] = 'x' * 200000
    summary, details = market_tickers({'tickers': [row] * 101}, 'synthetic')
    import json
    assert len(json.dumps(summary)) < 20000
    assert details['received_count'] == 101 and details['truncated'] is True
    assert len(details['rows']) == 100
    assert details['rows'][0]['raw']['market']['logo'] == row['market']['logo']


def test_one_holder_point_is_not_an_observed_change():
    summary, _ = holders_history(history([['2026-01-01T00:00:00Z', 10]]), MINT, 'synthetic')
    assert summary.get('change_addresses') is None
    assert summary.get('change_percent') is None


def test_worst_bounded_investor_recheck_default_wire_is_manifest(tmp_path):
    from token_thesis.server import compact_response, MCP_RESPONSE_CHAR_BUDGET
    from token_thesis.service import compare_evidence
    from mcp.types import CallToolResult, TextContent
    from pydantic_core import to_json
    client = InvestorClient()
    r = Research(client, Store(tmp_path), control_probe=lambda m: {})
    a = r.analyze(MINT, fetch_sources=False)
    summary, details = market_tickers({'tickers': [ticker() for _ in range(100)]}, 'synthetic')
    a['investor_details']['market_tickers'] = details
    a['investor_evidence']['markets'] = summary
    a['investor_details']['holders_history']['points'] = [['2026-01-01T00:00:00Z', i] for i in range(400)]
    b = deepcopy(a)
    for row in b['investor_details']['market_tickers']['rows']:
        row['normalized']['cost_to_move_down_usd'] = '90'
    b['investor_details']['holders_history']['points'][-1][1] = 900
    b['comparison'] = {'evidence': compare_evidence(a, b)}
    compact = compact_response(b, tmp_path)
    assert compact.get('code') != 'response_budget_exceeded'
    change = compact['comparison']['evidence']['investor']['markets']
    assert change['read_section'] == 'comparison.evidence.investor.markets'
    assert 'old' not in change and 'new' not in change
    result = CallToolResult(content=[TextContent(type='text', text=to_json(compact).decode())], structuredContent=compact)
    assert len(result.model_dump_json()) <= MCP_RESPONSE_CHAR_BUDGET


@pytest.mark.parametrize('bad_value', ['false', None, 0, {}])
def test_unknown_or_malformed_incentive_flag_is_not_clean(bad_value):
    row = ticker(); row['market']['has_trading_incentive'] = bad_value
    summary, details = market_tickers({'tickers': [row]}, 'synthetic')
    assert summary['usable_count'] == 0
    assert 'trading_incentive_unknown_or_malformed' in details['rows'][0]['excluded_reasons']


def test_oversized_numeric_fields_do_not_bloat_default_summary():
    row = ticker(); row['cost_to_move_down_usd'] = '8' * 200000
    summary, details = market_tickers({'tickers': [row]}, 'synthetic')
    import json
    assert len(json.dumps(summary)) < 10000
    assert summary['usable_count'] == 0
    assert details['rows'][0]['raw']['cost_to_move_down_usd'] == row['cost_to_move_down_usd']


def test_market_summary_keeps_flags_and_exclusion_reason_counts():
    good = ticker(); bad = ticker(); bad['is_anomaly'] = True
    summary, details = market_tickers({'tickers': [good, bad]}, 'synthetic')
    assert summary['exclusion_reason_counts'] == {'is_anomaly_true': 1}
    assert summary['ranked_markets'][0]['is_stale'] is False
    assert summary['ranked_markets'][0]['is_anomaly'] is False
    assert summary['source_id'] == 'market_tickers'


def test_supply_missing_fields_and_inconsistent_denominators_are_explicit():
    data = {'id': 'synthetic', 'supply_data': {'total_supply': '100', 'circulating_supply': '120'},
            'non_circulating_wallets': []}
    result = supply_diagnostics(data, {'total_supply': '101', 'circulating_supply': True}, 'synthetic')
    assert 'circulating_exceeds_total' in result['data_quality']
    assert 'missing_supply_timestamp' in result['data_quality']
    assert 'outstanding_supply' in result['unavailable_fields']
    assert result['coin_market_data_denominators']['circulating_supply'] is None
    assert result['denominator_differences']['total_supply'] == {'breakdown': '100', 'coin_market_data': '101'}


def test_conflicting_supply_identity_cannot_remain_citable_after_http_success(tmp_path):
    class Conflict(InvestorClient):
        def get(self, path, params=None):
            if path.endswith('/supply_breakdown'):
                return {'id': 'wrong', 'supply_data': {'total_supply': '100'}}
            result = super().get(path, params)
            if '/coins/solana/contract/' in path:
                result['has_supply_breakdown'] = True
            return result
    a = Research(Conflict(), Store(tmp_path), control_probe=lambda m: {}).analyze(MINT, fetch_sources=False)
    assert a['investor_evidence']['supply_diagnostics']['status'] == 'unavailable'
    assert 'supply_breakdown' not in citable_evidence(a)
    assert a['supply_breakdown']['id'] == 'wrong'


def test_finite_large_exponent_volume_cannot_crash_market_depth():
    row = ticker(); row['converted_volume']['usd'] = '1e1000000'
    summary, details = market_tickers({'tickers': [row]}, 'synthetic')
    assert summary['usable_count'] == 1
    assert summary['ranked_markets'][0]['volume_usd'] is None
