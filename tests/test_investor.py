"""Synthetic investor evidence; never contacts a provider."""
from test_service import FakeClient, MINT
from token_thesis.service import Research, citable_evidence
from token_thesis.store import Store


class InvestorClient(FakeClient):
    def get(self, path, params=None):
        if path.endswith('/holders_chart'):
            assert params == {'days': '30'}
            return {'data': {'id': 'request-not-mint', 'type': 'token_holders_snapshot', 'attributes': {
                'token_holders_list': [['2026-01-01T00:00:00Z', 100], ['2026-01-04T00:00:00Z', 120]]}},
                'meta': {'token': {'address': MINT}}}
        if '/coins/solana/contract/' in path:
            return {'id': 'synthetic', 'platforms': {'solana': MINT}, 'market_data': {}}
        if path.endswith('/tickers'):
            assert params == {'order': 'volume_desc', 'page': 1, 'depth': 'true'}
            return {'name': 'Synthetic', 'tickers': [ticker()]}
        return super().get(path, params)


def ticker():
    return {'coin_id': 'synthetic', 'target_coin_id': 'usd', 'base': 'SYN', 'target': 'USD',
            'market': {'identifier': 'test', 'name': 'Test', 'has_trading_incentive': False},
            'converted_volume': {'usd': '100'}, 'converted_last': {'usd': '1'}, 'last': '1',
            'bid_ask_spread_percentage': '0.2', 'cost_to_move_up_usd': '120', 'cost_to_move_down_usd': '80',
            'is_stale': False, 'is_anomaly': False, 'trust_score': None,
            'timestamp': '2026-01-04T00:00:00Z', 'last_traded_at': '2026-01-04T00:00:00Z',
            'last_fetch_at': '2026-01-04T00:00:00Z'}


def test_historical_holders_collected_persisted_with_actual_range(tmp_path):
    r = Research(InvestorClient(), Store(tmp_path), control_probe=lambda mint: {'status': 'unavailable'})
    a = r.analyze(MINT, fetch_sources=False)
    h = a['investor_evidence']['holders_history']
    assert h['change_addresses'] == 20 and h['change_percent'] == '20'
    assert h['point_count'] == 2 and h['gap_count'] == 1
    assert h['first_at'] == '2026-01-01T00:00:00Z'
    assert h['last_at'] == '2026-01-04T00:00:00Z'
    assert h['requested_days'] == '30' and h['complete_requested_window'] is False
    assert 'holders_history' in citable_evidence(a)
    assert r.store.load(a['id']) == a


def test_market_depth_connected_with_orientation_and_focused_read(tmp_path):
    from token_thesis.server import compact_response, analysis_section
    from token_thesis.report import render
    r = Research(InvestorClient(), Store(tmp_path), control_probe=lambda mint: {'status': 'unavailable'})
    a = r.analyze(MINT, fetch_sources=False)
    m = a['investor_evidence']['markets']
    assert m['usable_count'] == 1 and m['complete'] is False
    assert m['ranked_markets'][0]['asset_side'] == 'base'
    assert m['ranked_markets'][0]['base_sell_2pct_usd'] == '80'
    assert 'market_tickers' in citable_evidence(a)
    compact = compact_response(a, tmp_path)
    assert 'investor_details' not in compact
    assert 'investor_details' in compact['response_projection']['focused_sections']
    assert analysis_section(a, 'investor_details.market_tickers')['value']['rows'][0]['raw']['trust_score'] is None
    assert '2%' in render(a) and '80' in render(a)


def test_supply_diagnostics_anomaly_and_capability_are_not_unlocks(tmp_path):
    class SupplyClient(InvestorClient):
        def get(self, path, params=None):
            if path.endswith('/supply_breakdown'):
                return {'id': 'synthetic', 'supply_data': {'total_supply': '100', 'circulating_supply': '70',
                        'non_circulating_supply': '30', 'outstanding_supply': '0', 'last_updated': '2026-01-02T00:00:00Z'},
                        'non_circulating_wallets': [{'address': 'wallet', 'label': 'team?', 'anomaly': True, 'balance': '30'}]}
            result = super().get(path, params)
            if '/coins/solana/contract/' in path:
                result['has_supply_breakdown'] = True
                result['market_data']['total_supply'] = '000100'
            return result
    from token_thesis.report import render
    a = Research(SupplyClient(), Store(tmp_path), control_probe=lambda m: {}).analyze(MINT, fetch_sources=False)
    s = a['investor_evidence']['supply_diagnostics']
    assert s['anomalous_wallet_count'] == 1
    assert s['supply_updated_at'] == '2026-01-02T00:00:00Z'
    assert s['non_circulating_supply'] == '30'
    assert s['scope'] == 'coingecko-coin-all-platforms:synthetic'
    assert 'last known-good' in s['warning']
    assert a['investor_details']['supply_inputs']['coin_market_data_denominators']['total_supply'] == '000100'
    assert a['investor_evidence']['future_unlocks']['status'] == 'not_established'
    assert a['investor_evidence']['historical_supply']['status'] == 'unavailable_on_current_plan'
    assert a['coverage']['unlocks']['status'] == 'not_established'
    assert 'unlock' in render(a) and 'аномал' in render(a, 'ru')
    assert '100 → 120' in render(a)
    assert 'не люди' in render(a, 'ru')
    assert 'базового актива' in render(a, 'ru')


def test_recheck_compares_investor_values_not_cache_times(tmp_path):
    from token_thesis.service import compare_evidence
    from copy import deepcopy
    r = Research(InvestorClient(), Store(tmp_path), control_probe=lambda m: {})
    a = r.analyze(MINT, fetch_sources=False)
    b = deepcopy(a)
    b['investor_details']['market_tickers']['rows'][0]['raw']['last_fetch_at'] = '2026-01-05T00:00:00Z'
    assert not compare_evidence(a, b)['investor']
    b['investor_details']['market_tickers']['rows'][0]['normalized']['cost_to_move_down_usd'] = '90'
    assert compare_evidence(a, b)['investor']
    c = r.recheck(a['id'], fetch_sources=False)
    assert c['analysis']['investor_details'] == a['investor_details']
    assert c['needs_reassessment'] is True
    assert r.store.load(a['id']) == a
