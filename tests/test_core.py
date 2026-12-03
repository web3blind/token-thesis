import copy
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor

import pytest
from token_thesis.core import validate_mint, number, compare, evaluate_conditions
from token_thesis.store import Store

MINT = 'So11111111111111111111111111111111111111112'

def metric(v, scope='token:solana:'+MINT, unit='USD', at='2026-12-03T00:00:00Z'):
    return dict(value=v, scope=scope, unit=unit, source='token', upstream_at=at)

def snapshot(value='100'):
    return dict(schema_version=1, mint=MINT, network='solana', created_at='2026-12-03T00:00:00Z', metrics={'price_usd': metric(value)}, pools=[], sources=[])

@pytest.mark.parametrize('bad', ['SOL', '', '../state', '0'*44, '1'*31, '1'*45, 'So1111111111111111111111111111111111111111O'])
def test_invalid_mint(bad):
    with pytest.raises(ValueError): validate_mint(bad)

def test_valid_mint(): assert validate_mint(MINT) == MINT

@pytest.mark.parametrize('bad', [None, '', 'NaN', 'Infinity', '-1', True, {}, []])
def test_missing_or_invalid_number(bad): assert number(bad) is None

def test_decimal_precision(): assert number('0.00000000000000000001') == Decimal('1e-20')

def test_delta_is_decimal_not_float():
    old=snapshot('0.1');new=snapshot('0.3')
    d=compare(old,new)['metrics']['price_usd']
    assert d['absolute']=='0.2' and d['percent']=='200'

def test_zero_baseline_has_no_percentage():
    assert compare(snapshot('0'),snapshot('3'))['metrics']['price_usd']['percent'] is None

def test_missing_is_not_zero():
    d=compare(snapshot('100'),snapshot(None))['metrics']['price_usd']
    assert d['status']=='unavailable' and 'percent' not in d

def test_different_scope_not_compared():
    a=snapshot();b=snapshot('90');b['metrics']['price_usd']['scope']='other'
    assert compare(a,b)['metrics']['price_usd']['status']=='not_comparable'

def test_different_unit_not_compared():
    a=snapshot();b=snapshot('90');b['metrics']['price_usd']['unit']='tokens'
    assert compare(a,b)['metrics']['price_usd']['status']=='not_comparable'

def test_same_upstream_timestamp_is_flagged():
    assert compare(snapshot(),snapshot())['metrics']['price_usd']['upstream_timestamp_unchanged'] is True

def test_cross_mint_comparison_refused():
    b=snapshot();b['mint']='11111111111111111111111111111111'
    with pytest.raises(ValueError):compare(snapshot(),b)

def test_pool_migration_not_dollar_delta():
    a=snapshot();b=snapshot();a['pools']=[{'address':'a'}];b['pools']=[{'address':'b'}]
    assert compare(a,b)['pool_set_changed'] is True

def test_conditions_unknown_and_failed():
    s=snapshot('10');out=evaluate_conditions(s,[{'metric':'price_usd','op':'<=','value':'5'},{'metric':'market_cap_usd','op':'>=','value':'1'}])
    assert [x['status'] for x in out]==['failed','unknown']

@pytest.mark.parametrize('rule', [{'metric':'price_usd','op':'bad','value':'5'},{'metric':'price_usd','op':'>=','value':'NaN'},{'metric':'price_usd','op':'>='}])
def test_invalid_conditions_refused(rule):
    with pytest.raises(ValueError):evaluate_conditions(snapshot(),[rule])

def test_store_persists_immutable_snapshots(tmp_path):
    store=Store(tmp_path);first=store.save(snapshot());store.save(snapshot('3'))
    assert Store(tmp_path).load(first['id'])['metrics']['price_usd']['value']=='100'
    assert len(Store(tmp_path).list())==2 and (tmp_path/'state.json').is_file()

def test_concurrent_store_updates_not_lost(tmp_path):
    with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(lambda _:Store(tmp_path).save(snapshot()),range(10)))
    assert len(Store(tmp_path).list())==10

@pytest.mark.parametrize('bad', ['../../.env','../state','unknown','a'*33])
def test_store_rejects_bad_identifiers(tmp_path,bad):
    with pytest.raises(ValueError):Store(tmp_path).load(bad)

def test_snapshot_save_does_not_mutate_input(tmp_path):
    s=snapshot();orig=copy.deepcopy(s);Store(tmp_path).save(s);assert s==orig
