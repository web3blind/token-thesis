"""Observation-time validity must not rewrite provider evidence or numeric rules."""
import copy

import pytest
from token_thesis.core import compare, compare_conditions, evaluate_conditions

MINT = 'So11111111111111111111111111111111111111112'
FUTURE = '9999-12-31T23:59:59Z'
RULE = {'metric': 'price_usd', 'op': '>', 'value': '0'}


def snapshot(upstream_at, retrieved_at='2026-12-03T12:00:00Z'):
    return {'mint': MINT, 'network': 'solana', 'created_at': '2026-12-04T00:00:00Z',
            'market_observed_at': '2026-12-03T13:00:00Z', 'conditions': [RULE],
            'sources': [{'id': 'token', 'retrieved_at': retrieved_at}],
            'metrics': {'price_usd': {'value': '1', 'scope': 'token:' + MINT,
                        'unit': 'USD', 'source': 'token', 'upstream_at': upstream_at,
                        'retrieved_at': retrieved_at}}, 'pools': []}


@pytest.mark.parametrize('bad_side', ['current', 'baseline'])
def test_future_timestamp_does_not_confirm_metric_or_condition(bad_side):
    old = snapshot('2026-12-03T10:00:00Z')
    new = snapshot('2026-12-03T11:00:00Z')
    (new if bad_side == 'current' else old)['metrics']['price_usd']['upstream_at'] = FUTURE
    originals = copy.deepcopy((old, new))
    metric = compare(old, new)['metrics']['price_usd']
    assert metric['observation_freshness'] == 'invalid_timestamp'
    assert metric['status'] == 'unchanged' and metric['absolute'] == '0'
    assert metric['upstream_timestamp_unavailable']
    current, transitions = compare_conditions(old, new)
    assert current[0]['status'] == 'passed'  # Numeric evaluation is not freshness confirmation.
    assert current[0]['observation_freshness'] == 'invalid_timestamp'
    assert transitions[0]['observation_freshness'] == 'invalid_timestamp'
    if bad_side == 'current':
        assert evaluate_conditions(new, [RULE])[0]['observation_freshness'] == 'invalid_timestamp'
    assert (old, new) == originals


@pytest.mark.parametrize('bad_side', ['current', 'baseline'])
def test_source_cutoffs_survive_legacy_metrics_and_later_revisions(bad_side):
    old = snapshot('2026-12-03T10:00:00Z')
    new = snapshot('2026-12-03T11:00:00Z')
    for item in (old, new):
        item['metrics']['price_usd'].pop('retrieved_at')
        item['created_at'] = '2026-12-20T00:00:00Z'  # Offline save is not a new observation.
    (new if bad_side == 'current' else old)['metrics']['price_usd']['upstream_at'] = '2026-12-03T12:30:00Z'
    assert compare(old, new)['metrics']['price_usd']['observation_freshness'] == 'invalid_timestamp'
    assert compare_conditions(old, new)[0][0]['observation_freshness'] == 'invalid_timestamp'


@pytest.mark.parametrize('fallback', ['market_observed_at', 'created_at'])
def test_legacy_snapshot_cutoff_is_not_replaced_by_present_time(fallback):
    old = snapshot('2026-12-03T10:00:00Z')
    new = snapshot('2026-12-03T14:00:00Z')
    for item in (old, new):
        item['metrics']['price_usd'].pop('retrieved_at')
        item['sources'] = []
        item[fallback] = '2026-12-03T13:00:00Z'
        if fallback == 'created_at':
            item.pop('market_observed_at')
    assert compare(old, new)['metrics']['price_usd']['observation_freshness'] == 'invalid_timestamp'


@pytest.mark.parametrize('at, expected', [
    ('2026-12-03T11:00:00Z', 'advanced'),
    ('2026-12-03T11:00:00+01:00', 'repeated'),
    ('2026-12-03T09:00:00Z', 'regressed'),
    ('2026-12-03T12:00:00Z', 'advanced'),
    ('2026-12-03T13:00:00+01:00', 'advanced'),
    ('2026-12-03T12:00:00.000000001Z', 'invalid_timestamp'),
])
def test_valid_past_and_timezone_equivalents_keep_their_semantics(at, expected):
    old = snapshot('2026-12-03T10:00:00Z')
    new = snapshot(at)
    assert compare(old, new)['metrics']['price_usd']['observation_freshness'] == expected
    assert compare_conditions(old, new)[0][0]['observation_freshness'] == expected


class TimestampClient:
    def __init__(self, *, holders=False):
        self.at = '2026-12-03T10:00:00Z'
        self.holders = holders

    def get(self, path, params=None):
        from token_thesis.client import APIError
        if path.endswith('/' + MINT):
            return {'data': {'attributes': {'address': MINT, 'price_usd': '1',
                    'last_updated_at': None if self.holders else self.at}}}
        if self.holders and path.endswith('/top_holders'):
            return {'data': {'attributes': {'last_updated_at': self.at,
                    'holders': [{'address': MINT, 'amount': '1', 'percentage': '100'}]}}}
        raise APIError(404)


@pytest.mark.parametrize('bad_at', [FUTURE, '2026-12-03T12:30:00Z'])
@pytest.mark.parametrize('holders', [False, True])
@pytest.mark.parametrize('bad_side', ['current', 'baseline'])
def test_recheck_future_only_observation_cannot_confirm_update(tmp_path, monkeypatch, holders, bad_side, bad_at):
    from token_thesis.service import Research
    from token_thesis.store import Store
    monkeypatch.setattr('token_thesis.service.now', lambda: '2026-12-03T12:00:00Z')
    transport = TimestampClient(holders=holders)
    research = Research(transport, Store(tmp_path))
    if bad_side == 'baseline':
        transport.at = bad_at
    old = research.analyze(MINT, conditions=[RULE], fetch_sources=False)
    original_bytes = (tmp_path / 'snapshots' / (old['id'] + '.json')).read_bytes()
    transport.at = bad_at if bad_side == 'current' else '2026-12-03T11:00:00Z'
    new = research.recheck(old['id'], fetch_sources=False)
    delta = new['comparison']
    assert delta['independent_update_confirmed'] is False
    if holders:
        assert delta['holders_observation_freshness'] == 'invalid_timestamp'
    else:
        assert delta['metrics']['price_usd']['observation_freshness'] == 'invalid_timestamp'
        assert new['analysis']['condition_results'][0]['observation_freshness'] == 'invalid_timestamp'
    assert research.store.load(old['id']) == old
    assert (tmp_path / 'snapshots' / (old['id'] + '.json')).read_bytes() == original_bytes
    expected_at = bad_at if bad_side == 'current' else transport.at
    source = next(s for s in new['analysis']['sources'] if s['id'] == ('holders' if holders else 'token'))
    assert source['upstream_at'] == expected_at
    assert new['needs_reassessment'] is True


@pytest.mark.parametrize('holders', [False, True])
@pytest.mark.parametrize('at, expected', [
    ('2026-12-03T11:00:00Z', 'advanced'),
    ('2026-12-03T11:00:00+01:00', 'repeated'),
])
def test_recheck_valid_observation_progress_still_confirms_only_real_advance(tmp_path, monkeypatch, holders, at, expected):
    from token_thesis.service import Research
    from token_thesis.store import Store
    monkeypatch.setattr('token_thesis.service.now', lambda: '2026-12-03T12:00:00Z')
    transport = TimestampClient(holders=holders)
    research = Research(transport, Store(tmp_path))
    old = research.analyze(MINT, fetch_sources=False)
    transport.at = at
    delta = research.recheck(old['id'], fetch_sources=False)['comparison']
    assert delta['independent_update_confirmed'] is (expected == 'advanced')
    freshness = delta['holders_observation_freshness'] if holders else delta['metrics']['price_usd']['observation_freshness']
    assert freshness == expected
    assert research.store.load(old['id']) == old
