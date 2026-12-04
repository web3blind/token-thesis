"""Synthetic local integration; no real RPC or provider requests are permitted."""
from copy import deepcopy
import json
from decimal import Decimal

import pytest
from token_thesis import cli
from token_thesis.core import now
from token_thesis.report import render, html_report
from token_thesis.risk_evidence import (RiskEvidence, holder_summary, normalize_holder_sample,
                                       semantic_controls, control_slot_freshness)
from token_thesis.service import Research, citable_evidence
from token_thesis.solana_risk import LEGACY, TOKEN_2022, MAINNET
from token_thesis.store import Store
from token_thesis.web import extract_page
from test_service import FakeClient, MINT

H1, H2, H3 = LEGACY, TOKEN_2022, '11111111111111111111111111111111'
URL = 'https://example.org/holders'
TIME = '2026-01-01T00:00:00Z'


def controls(mint=MINT):
    return {'status': 'ok', 'mint': mint, 'program': TOKEN_2022, 'decimals': 6,
            'supply_raw': '100000000', 'supply_tokens': '100',
            'controls': {'mint_authority': None, 'freeze_authority': None,
                         'permanent_delegate': {'status': 'absent'},
                         'transfer_hook': {'status': 'disabled', 'authority': H1,
                                           'program_id': None, 'can_update_program': True},
                         'transfer_fee_config': {'status': 'absent'},
                         'default_account_state': {'status': 'absent'},
                         'non_transferable': {'status': 'absent'},
                         'unassessed_extensions': [{'type': 18, 'length': 64, 'sha256': 'a'*64}]},
            'provenance': {'slot': 100, 'genesis_hash': MAINNET, 'commitment': 'finalized',
                           'rpc': 'https://api.mainnet-beta.solana.com', 'retrieved_at': TIME,
                           'account_sha256': 'b'*64},
            'limitations': ['Synthetic test evidence. Program upgrade powers unassessed.']}


class RiskClient(FakeClient):
    def get(self, path, params=None):
        if path.endswith('/top_holders'):
            return {'data': {'attributes': {'last_updated_at': TIME, 'holders': [
                {'address': H1, 'amount': '30.000001', 'label': 'staking?', 'percentage': '30'},
                {'address': H2, 'amount': '20', 'label': 'exchange', 'percentage': '20'},
                {'address': H3, 'amount': '10', 'label': None, 'percentage': '10'}]}}}
        payload = super().get(path, params)
        if path.endswith('/' + MINT):
            payload['data']['attributes']['decimals'] = 6
        return payload


Harness = Research  # Exercise the connected production path, not a simulated collect hook.


@pytest.fixture(autouse=True)
def no_real_rpc(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Real network probe forbidden in integration tests')
    monkeypatch.setattr('token_thesis.risk_evidence.probe_mint_controls', forbidden)
    monkeypatch.setattr('token_thesis.solana_risk.probe_mint_controls', forbidden)


@pytest.fixture
def research(tmp_path, monkeypatch):
    text = 'Agent-supplied classification leads: ' + H1 + ' staking; ' + H2 + ' exchange. No ownership guarantee.'
    monkeypatch.setattr('token_thesis.service.fetch_page', lambda url: {'url': url, **extract_page('<p>' + text + '</p>', url)})
    return Harness(RiskClient(), Store(tmp_path), control_probe=controls)


def baseline(research):
    return research.analyze(MINT, project_urls=[URL])


def entry(research, snapshot, address=H1, category='staking', confirmed=True):
    ref = research.read_document(snapshot['id'], URL)['citation']
    return {'category': category, 'confirmed': confirmed, 'notes': 'Host attests classification; not automatically verified.',
            'evidence_refs': [ref] if confirmed else []}


def test_rpc_failure_retains_market_facts_and_is_not_citable(research):
    def fail(mint):
        raise RuntimeError('secret raw RPC BODY must not leak')
    research.control_probe = fail
    a = baseline(research)
    assert a['metrics']['price_usd']['value'] == '0.5'
    assert a['mint_controls']['status'] == 'unavailable'
    assert 'raw RPC' not in json.dumps(a)
    assert 'solana_controls' not in citable_evidence(a)
    assert a['holder_concentration']['status'] == 'sample_only'
    with pytest.raises(ValueError):
        research.save_thesis(a['id'], 'Not a safety verdict', ['solana_controls'])


def test_available_controls_are_separate_citable_evidence(research):
    a = baseline(research)
    assert 'solana_controls' in citable_evidence(a)
    saved = research.save_thesis(a['id'], 'Retained transfer-hook authority is a control risk.', ['solana_controls'])
    assert saved['assessment']['evidence_refs'] == ['solana_controls']
    source = next(s for s in a['sources'] if s['id'] == 'solana_controls')
    assert source['provider'] == 'Solana RPC' and source['slot'] == 100
    assert source['genesis_hash'] == MAINNET and source['commitment'] == 'finalized'


def test_exact_ui_normalization_and_unverified_labels(research):
    a = baseline(research)
    h = a['holder_concentration']
    assert h['total_supply_raw'] == '100000000'
    assert h['rows'][0]['balance_raw'] == '30000001'
    assert h['excluded_staking_count'] == 0
    assert len(h['unknown_attribution_addresses']) == 3
    assert h['metrics']['sample_percent_total_supply'] == '60.000001'
    assert h['provider_labels'][0]['kind'] == 'unverified_provider_label_not_attribution'
    assert h['timing']['holders_upstream_at'] == TIME
    assert 'nonsynchronous' in h['timing']['warning']
    assert a['metrics']['top10_holders_pct']['value'] == '50'  # provider metric preserved separately
    # Real provider UI shape from the handoff; still synthetic quantities, no network.
    a['metrics']['solana_total_supply']['value'] = '1000000000000'
    a['holders']['data']['holders'][0]['amount'] = '229261858182.10397'
    assert normalize_holder_sample(a)['rows'][0]['balance_raw'] == '229261858182103970'


@pytest.mark.parametrize('bad', ['0.0000001', 'NaN', 'Infinity', '-1', '1e10000000', '0e-100000000', 'x', None, True, 0.1, '9'*257, '18446744073709551616', Decimal('1.' + '0'*700 + '1')])
def test_malformed_or_inexact_ui_amount_fails_closed(research, bad):
    a = baseline(research)
    a['holders']['data']['holders'][0]['amount'] = bad
    assert holder_summary(a)['status'] == 'unavailable'


@pytest.mark.parametrize('mutation', ['missing_decimals', 'mismatch', 'invalid_decimals', 'global_scope', 'global_source', 'zero_supply', 'no_holders', 'excess_sample', 'duplicate'])
def test_missing_or_mismatched_scope_fails_closed(research, mutation):
    a = baseline(research)
    if mutation == 'missing_decimals':
        a['metadata'].pop('token_decimals'); a['mint_controls']['status'] = 'unavailable'
    elif mutation == 'mismatch': a['metadata']['token_decimals'] = 9
    elif mutation == 'invalid_decimals': a['metadata']['token_decimals'] = '6'
    elif mutation == 'global_scope': a['metrics']['solana_total_supply']['scope'] = 'coingecko-coin-all-platforms:x'
    elif mutation == 'global_source': a['metrics']['solana_total_supply']['source'] = 'coin'
    elif mutation == 'zero_supply': a['metrics']['solana_total_supply']['value'] = '0'
    elif mutation == 'no_holders': a['holders']['data']['holders'] = []
    elif mutation == 'excess_sample': a['holders']['data']['holders'][0]['amount'] = '99'
    elif mutation == 'duplicate': a['holders']['data']['holders'][1]['address'] = H1
    assert holder_summary(a)['status'] == 'unavailable'


def test_rpc_decimals_fallback_but_not_rpc_supply_substitution(research):
    a = baseline(research)
    a['metadata'].pop('token_decimals')
    assert normalize_holder_sample(a)['decimals'] == 6
    a['metrics'].pop('solana_total_supply')
    assert holder_summary(a)['status'] == 'unavailable'


def test_verified_staking_only_excluded_and_revision_immutable_offline(research):
    a = baseline(research)
    covered = research.set_coverage(a['id'], {'control_governance': {
        'status': 'supported', 'notes': 'Parsed control evidence', 'evidence_refs': ['solana_controls']}}, 'host')
    t = research.save_thesis(covered['id'], 'Prior reasoning', ['token'])
    research.client = None  # annotation must not refetch CoinGecko or read secrets
    b = research.attribute_holders(t['id'], {H1: entry(research, t), H2: entry(research, t, H2, 'exchange')}, 'host-agent')
    assert len(research.store.list()) == 4
    assert b['holder_concentration']['excluded_staking_count'] == 1
    assert b['holder_concentration']['excluded_staking_raw'] == '30000001'
    assert b['holder_concentration']['metrics']['observed_nonstaking_subset_percent_total_supply'] == '30'
    assert b['holder_concentration']['unknown_attribution_addresses'] == [H3]
    assert b['metrics'] == t['metrics'] and b['market_observed_at'] == t['market_observed_at']
    assert b['previous_assessment']['text'] == 'Prior reasoning' and 'assessment' not in b
    assert b['assessment_review'] == 'requires_agent_review'
    assert b['question_coverage']['control_governance']['review_required']
    assert research.store.load(a['id']) == a and research.store.load(t['id']) == t
    assert b['holder_attributions'][H1]['kind'] == 'agent_attribution_not_verified_truth'
    cleared = research.attribute_holders(b['id'], {H1: entry(research, b, confirmed=False)}, 'host-agent')
    assert cleared['holder_concentration']['excluded_staking_count'] == 0
    assert research.store.load(b['id']) == b


@pytest.mark.parametrize('category', ['exchange', 'liquidity_pool', 'vesting', 'treasury', 'custodian', 'unknown'])
def test_nonstaking_classifications_stay_in_adjusted_view(research, category):
    a = baseline(research)
    b = research.attribute_holders(a['id'], {H1: entry(research, a, category=category)}, 'host')
    assert b['holder_concentration']['excluded_staking_count'] == 0
    assert b['holder_concentration']['metrics']['observed_nonstaking_subset_percent_total_supply'] == '60.000001'


@pytest.mark.parametrize('bad', ['no_refs', 'bare_url', 'forged_hash', 'unknown_address', 'generic_text', 'different_mint', 'bad_category', 'not_bool'])
def test_invalid_attribution_rejected_without_new_snapshot(research, bad):
    a = baseline(research)
    address, e = H1, entry(research, a)
    if bad == 'no_refs': e['evidence_refs'] = []
    elif bad == 'bare_url': e['evidence_refs'] = [URL]
    elif bad == 'forged_hash': e['evidence_refs'][0]['chunk_sha256'] = '0'*64
    elif bad == 'unknown_address': address = MINT
    elif bad == 'generic_text':
        # Valid hash/offsets but cited fragment does not identify this holder.
        e['evidence_refs'] = [research.read_document(a['id'], URL, 0, 20)['citation']]
    elif bad == 'different_mint':
        other = deepcopy(a); other['mint'] = H3
        other = research.store.save(other)
        e['evidence_refs'] = [research.read_document(other['id'], URL)['citation']]
    elif bad == 'bad_category': e['category'] = 'team-by-default'
    elif bad == 'not_bool': e['confirmed'] = 'true'
    before = len(research.store.list())
    with pytest.raises(ValueError): research.attribute_holders(a['id'], {address: e}, 'host')
    assert len(research.store.list()) == before
    assert research.store.load(a['id']) == a


@pytest.mark.parametrize('change', ['recheck', 'unavailable', 'changed_content', 'unchanged'])
def test_annotation_refresh_preserves_history_and_never_reuses_new_market_exclusion(research, change):
    a = baseline(research)
    b = research.attribute_holders(a['id'], {H1: entry(research, a)}, 'host')
    new = deepcopy(b)
    if change == 'unavailable': new['documents'][0]['status'] = 'unavailable'
    elif change == 'changed_content':
        page = extract_page('<p>' + H1 + ' new source text</p>', URL)
        new['documents'][0].update(page, document_ref=research.store.save_document(page))
        new['documents'][0].pop('full_text', None)
    research.refresh_holder_attributions(new, b, market_recheck=change == 'recheck')
    if change == 'unchanged':
        assert new['holder_concentration']['excluded_staking_count'] == 1
        assert 'holder_attribution_history' not in new
    else:
        assert not new['holder_attributions']
        assert new['holder_concentration']['excluded_staking_count'] == 0
        assert new['holder_attribution_history'][-1]['attributions'][H1] == b['holder_attributions'][H1]
        assert new['needs_reassessment']
    assert research.store.load(b['id']) == b


def test_semantic_control_change_ignores_fetch_supply_slot_noise(research):
    a = baseline(research)
    b = deepcopy(a)
    b['mint_controls']['provenance'].update(slot=101, account_sha256='f'*64, retrieved_at=now())
    b['mint_controls']['supply_raw'] = '99'
    assert semantic_controls(a) == semantic_controls(b)
    b['mint_controls']['controls']['transfer_hook']['authority'] = H2
    assert semantic_controls(a) != semantic_controls(b)
    b['mint_controls']['status'] = 'unavailable'
    assert semantic_controls(a) != semantic_controls(b)


@pytest.mark.parametrize(('slot', 'expected'), [(101, 'advanced'), (100, 'repeated'), (99, 'regressed'), (None, 'unavailable')])
def test_slot_freshness_never_price_freshness(research, slot, expected):
    a = baseline(research); b = deepcopy(a)
    b['mint_controls']['provenance']['slot'] = slot
    freshness = control_slot_freshness(a, b)
    assert freshness['status'] == expected
    assert freshness['confirms_price_freshness'] is False
    assert freshness['scope'] == 'solana_controls_only'
    assert b['metrics']['price_usd'] == a['metrics']['price_usd']
    b['comparison'] = {'solana_controls_observation_freshness': freshness}
    assert 'Not evidence of fresh market prices.' in render(b)


def test_readable_bilingual_risk_report_escaping_and_hook_warning(research):
    a = baseline(research)
    a['mint_controls']['limitations'].append('<script>alert(1)</script> [bad](javascript:alert(1))')
    a['holder_concentration']['provider_labels'][0]['label'] = '<img src=x onerror=alert(1)>'
    en, ru, html = render(a), render(a, 'ru'), html_report(a)
    assert 'retained authority can enable/update its program' in en
    assert 'Риски управления mint и концентрации' in ru
    assert 'TOTAL Solana mint supply' in en and 'raw units' in en
    assert 'not the complete distribution' in en and 'unassessed' in en
    assert '50 %' in en  # unchanged provider concentration, separate from sample
    assert '<script>' not in html and '<img src=x' not in html
    assert 'href="javascript:' not in html
    assert '&lt;script&gt;' in html


def test_cli_attribution_offline_revision_with_validated_json(research, tmp_path, monkeypatch, capsys):
    a = baseline(research)
    payload = tmp_path / 'attrs.json'
    payload.write_text(json.dumps({H1: entry(research, a)}))
    research.client = None
    monkeypatch.setattr(cli, 'Research', lambda *args, **kwargs: research)
    monkeypatch.setattr('sys.argv', ['token-thesis', '--state-dir', str(tmp_path), 'attribute-holders', a['id'], str(payload), '--attributed-to', 'cli-host'])
    cli.main()
    saved = json.loads(capsys.readouterr().out)
    assert research.store.load(saved['id']) == saved
    assert saved['holder_concentration']['excluded_staking_count'] == 1


@pytest.mark.parametrize('payload', ['[]', '{"x": NaN}', 'x'*200001])
def test_cli_bad_json_never_writes_revision(research, tmp_path, monkeypatch, capsys, payload):
    a = baseline(research)
    path = tmp_path / 'bad.json'; path.write_text(payload)
    monkeypatch.setattr(cli, 'Research', lambda *args, **kwargs: research)
    monkeypatch.setattr('sys.argv', ['token-thesis', '--state-dir', str(tmp_path), 'attribute-holders', a['id'], str(path), '--attributed-to', 'cli-host'])
    before = len(research.store.list())
    with pytest.raises(SystemExit) as exc: cli.main()
    assert exc.value.code == 1
    assert len(research.store.list()) == before
    assert 'No result was fabricated' in capsys.readouterr().err
