"""Synthetic reference-only contracts; no explorer response fixtures."""
from token_thesis.explorer_evidence import collect_explorer

MINT = 'HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3'
OWNER = '11111111111111111111111111111111'

def coin(url=None):
    return {'id': 'synthetic', 'platforms': {'solana': MINT},
            'links': {'blockchain_site': [url or 'https://solscan.io/token/' + MINT]}}

def test_links_only_preserve_paired_numbers():
    result = collect_explorer(coin(), MINT, [{'address': OWNER, 'amount': '12', 'percentage': '3', 'label': 'Wallet 3'}])
    assert result['mode'] == 'references_only'
    assert result['observation_status'] == 'not_checked'
    row = result['holder_references'][0]
    assert row['provider_amount_tokens'] == '12'
    assert row['provider_percentage_total_supply'] == '3'
    assert row['references'][0]['url'] == 'https://solscan.io/account/' + OWNER
    assert row['coingecko_label'] == 'Wallet 3'
    assert 'source_id' not in row


def test_original_case_rejection_is_separate_from_canonical_reference():
    result = collect_explorer(coin('https://solscan.io/token/' + MINT.lower()), MINT, [])
    d = result['discovery'][0]
    assert d['original_url'].endswith(MINT.lower())
    assert d['original_status'] == 'invalid' and d['reason'] == 'mint_mismatch'
    assert d['derived_mint_url'].endswith(MINT)


def test_unsafe_unrelated_and_other_network_links_never_enable_derivation():
    urls = ['https://u@solscan.io/token/' + MINT, 'https://solscan.io.evil/token/' + MINT,
            'https://solscan.io/token/' + MINT + '?cluster=devnet',
            'https://explorer.solana.com/address/' + MINT + '?cluster=testnet',
            'https://solscan.io/account/' + MINT, 'https://solscan.io/token/' + OWNER,
            'https://etherscan.io/token/0x123', 'javascript:alert(1)', 'https://solscan.io:bad/token/' + MINT]
    for url in urls:
        e = collect_explorer(coin(url), MINT, [{'address': OWNER}])
        assert not e['discovery'][0]['derivation_eligible'], url
        assert e['holder_references'][0]['references'] == []


def test_empty_malformed_coin_and_rows_are_unknown_not_zero():
    for c in ({}, None, {'platforms': []}, {'platforms': {'solana': OWNER}, 'id': 'wrong'},
              {'platforms': {'solana': MINT}, 'id': 'missing-links'}):
        e = collect_explorer(c, MINT, [None, [], {}, {'address': 'bad'}, {'address': OWNER, 'amount': 1.2, 'percentage': '1e100000'}])
        assert e['discovery'] == []
        r = e['holder_references'][0]
        assert r['provider_amount_tokens'] is None
        assert r['provider_percentage_total_supply'] is None
        assert r['coingecko_label_status'] == 'unknown'


def test_sampling_dedupes_at_ten_and_accepts_zero_independently():
    rows = [{'address': '1' * 31 + c, 'amount': '0', 'percentage': '2'} for c in '123456789ABCDEFG']
    e = collect_explorer(coin(), MINT, rows + rows)
    assert len(e['holder_references']) == 10
    assert e['coverage']['outside_sample'] == len({r['address'] for r in rows}) - 10
    assert e['holder_references'][0]['provider_amount_tokens'] == '0'


def test_legacy_recheck_is_not_label_change_and_legacy_render_omits_claim():
    from token_thesis.explorer_evidence import compare_explorer, explorer_report
    from token_thesis.report import inert, link
    old = {'explorer_evidence': {'observations': [{'address': OWNER, 'label': 'CopiedHistoricalLabel'}]}}
    new = {'explorer_evidence': collect_explorer(coin(), MINT, [])}
    delta = compare_explorer(old, new)
    assert delta['status'] == 'historical_legacy_metadata_not_refreshed'
    assert 'CopiedHistoricalLabel' not in str(delta)
    assert 'CopiedHistoricalLabel' not in str(explorer_report(old, 'en', inert, link))


def test_report_actual_clickable_safe_links_and_paired_provider_numbers(tmp_path):
    from fixture_reference_mcp import ReferenceClient
    from test_service import MINT as FIXTURE_MINT
    from token_thesis.service import Research
    from token_thesis.store import Store
    from token_thesis.report import render
    r = Research(ReferenceClient(), Store(tmp_path), control_probe=lambda m: {})
    a = r.analyze(FIXTURE_MINT, project_urls=[], fetch_sources=False)
    for language in ('en', 'ru'):
        md = render(a, language=language)
        from token_thesis.report import html_report
        html = html_report(a, language=language)
        assert 'https://solscan.io/account/' + OWNER in md
        assert 'href="https://solscan.io/account/' + OWNER + '"' in html
        assert 'Wallet 3' in md and '12' in md and 'total supply' in md
        assert '<script' not in html


def test_provider_text_is_inert_and_bad_discovery_never_clickable():
    from token_thesis.explorer_evidence import explorer_report
    from token_thesis.report import inert, link
    from markdown_it import MarkdownIt
    e = collect_explorer(coin('javascript:alert(1)'), MINT,
                         [{'address': OWNER, 'label': '<script>alert(1)</script>[click](javascript:alert(1))'}])
    md = '\n'.join(explorer_report({'explorer_evidence': e}, 'en', inert, link))
    html = MarkdownIt('commonmark', {'html': False}).render(md)
    assert '<script>' not in html and 'href="javascript:' not in html
    assert e['holder_references'][0]['references'] == []


def test_solana_explorer_valid_original_and_derived_owner_are_distinct():
    e = collect_explorer(coin('https://explorer.solana.com/address/' + MINT), MINT, [{'address': OWNER}])
    assert e['discovery'][0]['original_status'] == 'valid'
    r = e['holder_references'][0]['references'][0]
    assert r['url'] == 'https://explorer.solana.com/address/' + OWNER
    assert r['kind'] == 'derived_owner_reference'
