"""Explorer navigation references only. No explorer transport or page observations."""
from urllib.parse import urlsplit
from .core import number, validate_mint

LIMIT = 10
PROVIDERS = {'solscan.io': ('Solscan', '/token/', '/account/'),
             'explorer.solana.com': ('Solana Explorer', '/address/', '/address/')}
WARNING = ('References are not evidence: explorer pages and labels have not been checked. '
           'CoinGecko labels are provider hints, not verified ownership or independence of control. '
           'Missing labels mean unknown. Balances, denominators and staking exclusions are unchanged.')
PURPOSE = ('For optional additional verification of address purpose, follow applicable site conditions. '
           'Check funds role, staking pool versus control, and access rights; links establish none of these facts.')


def _address(value):
    try:
        validate_mint(value)
        return True
    except (ValueError, TypeError):
        return False


def discover(coin, mint):
    platforms = coin.get('platforms') if isinstance(coin, dict) else None
    if not isinstance(platforms, dict) or platforms.get('solana') != mint or not coin.get('id') or not _address(mint):
        return []
    links = coin.get('links')
    urls = links.get('blockchain_site') if isinstance(links, dict) else None
    if not isinstance(urls, list):
        return []
    out, seen = [], set()
    for url in urls:
        if not isinstance(url, str) or not url or url in seen or len(url) > 2048:
            continue
        seen.add(url)
        provider, eligible, valid, reason = None, False, False, 'unsafe_url'
        host = ''
        try:
            p = urlsplit(url)
            host = p.hostname or ''
            safe = (p.scheme == 'https' and p.username is None and p.password is None
                    and p.port in (None, 443) and not p.query and not p.fragment
                    and p.netloc in (p.hostname, str(p.hostname) + ':443')
                    and not any(ord(c) < 33 or ord(c) == 127 for c in url))
            if safe:
                spec = PROVIDERS.get(host)
                reason = 'unsupported_provider'
                if spec:
                    provider, token_path, _ = spec
                    tail = p.path[len(token_path):] if p.path.startswith(token_path) else ''
                    # Even a case-damaged original must have an exact known route and
                    # case-insensitive identity match; unrelated tokens cannot enable a provider.
                    eligible = bool(tail and '/' not in tail and tail.lower() == mint.lower())
                    valid = eligible and tail == mint
                    reason = None if valid else 'mint_mismatch' if eligible else 'unsupported_route_or_other_mint'
        except (ValueError, TypeError):
            pass
        item = {'original_url': url, 'provider': provider, 'original_status': 'valid' if valid else 'invalid',
                'reason': reason, 'derivation_eligible': eligible}
        if eligible:
            item['derived_mint_url'] = 'https://' + host + PROVIDERS[host][1] + mint
            item['derivation_basis'] = 'same_verified_coingecko_coin_platforms.solana'
        out.append(item)
    return out


def _provider_number(value, maximum=None):
    n = None if isinstance(value, (float, bool)) else number(value)
    return str(n) if n is not None and n >= 0 and (maximum is None or n <= maximum) else None


def collect_explorer(coin, mint, holders):
    """Build references locally; no explorer acquisition is performed."""
    discovery = discover(coin, mint)
    providers = {}
    for item in discovery:
        if item['derivation_eligible']:
            url = urlsplit(item['derived_mint_url'])
            providers[url.hostname] = PROVIDERS[url.hostname]
    rows, seen = [], set()
    for row in holders if isinstance(holders, list) else []:
        if not isinstance(row, dict):
            continue
        address = row.get('address')
        if not _address(address) or address in seen:
            continue
        seen.add(address)
        if len(rows) >= LIMIT:
            continue
        label = row.get('label')
        rows.append({'address': address, 'provider_amount_tokens': _provider_number(row.get('amount')),
                     'provider_percentage_total_supply': _provider_number(row.get('percentage'), 100),
                     'percentage_denominator': 'CoinGecko holder row percentage of total supply; not global circulating supply',
                     'coingecko_label': label[:500] if isinstance(label, str) else None,
                     'coingecko_label_status': 'provider_hint_not_independently_verified' if isinstance(label, str) and label else 'unknown',
                     'observation_status': 'not_checked',
                     'references': [{'provider': spec[0], 'url': 'https://' + host + spec[2] + address,
                                     'kind': 'derived_owner_reference', 'basis': 'typed_coingecko_holder_address',
                                     'observation_status': 'not_checked'} for host, spec in providers.items()]})
    return {'mode': 'references_only', 'observation_status': 'not_checked', 'mint': mint,
            'network': 'solana-mainnet', 'discovery': discovery, 'holder_references': rows,
            'provenance': {'origin': 'same_verified_coingecko_coin_payload',
                           'coin_id': coin.get('id') if isinstance(coin, dict) and discovery else None,
                           'holder_origin': 'coingecko_top_holders'},
            'coverage': {'sample_limit': LIMIT, 'sampled_addresses': len(rows),
                         'distinct_holder_addresses': len(seen), 'outside_sample': max(0, len(seen) - len(rows)),
                         'explorer_requests': 0, 'status': 'not_checked'},
            'warning': WARNING, 'purpose': PURPOSE}


def compare_explorer(old, new):
    a, b = old.get('explorer_evidence', {}), new.get('explorer_evidence', {})
    if a and a.get('mode') != 'references_only':
        return {'status': 'historical_legacy_metadata_not_refreshed',
                'current_observation_status': 'not_checked',
                'warning': 'Historical experimental metadata remains in the previous immutable snapshot; no current label comparison is established.'}
    def references(e):
        return {'discovery': e.get('discovery', []),
                'holders': [{'address': r['address'], 'references': r['references']}
                            for r in e.get('holder_references', [])]}
    before, after = references(a), references(b)
    return {} if before == after else {'status': 'reference_or_sampling_changed', 'old': before, 'new': after,
                                      'current_observation_status': 'not_checked'}


def explorer_report(snapshot, language, inert, link):
    e = snapshot.get('explorer_evidence')
    if not e:
        return []
    ru = language == 'ru'
    if e.get('mode') != 'references_only':
        return ['', '### ' + ('Исторический эксперимент' if ru else 'Historical experiment'),
                'Исторические неподтверждённые метаданные сохранены в JSON; не обновлялись.' if ru else
                'Historical unverified metadata is retained in JSON, not refreshed.']
    lines = ['', '### ' + ('Ссылки на обозреватели — не проверены' if ru else 'Explorer references — not checked'),
             ('Страницы и метки обозревателей не читались. Ссылка не является доказательством. Метки CoinGecko — неподтверждённые подсказки, не доказательство владения или независимости контроля. Без метки роль неизвестна. Доли и исключения стейкинга не изменены.' if ru else WARNING),
             ('Для дополнительной проверки назначения адреса соблюдайте условия сайта: роль средств, стейкинг-пул или контроль, права доступа. Ссылки этих фактов не устанавливают.' if ru else PURPOSE)]
    for d in e['discovery']:
        original = link(d['original_url'], d['original_url']) if d['original_status'] == 'valid' else inert(d['original_url'])
        lines.append('- ' + ('Исходная / Original: ') + original + '; ' + inert(d['original_status']) + '; ' + inert(d['reason']))
        if d.get('derived_mint_url'):
            lines.append('  - ' + ('Отдельно выведенная / Separately derived: ') + link(d['derived_mint_url'], d['derived_mint_url']))
    for r in e['holder_references']:
        lines.append('- `' + inert(r['address']) + '`; CoinGecko tokens: ' + inert(r['provider_amount_tokens'] if r['provider_amount_tokens'] is not None else 'unknown')
                     + '; % total supply (CoinGecko): ' + inert(r['provider_percentage_total_supply'] if r['provider_percentage_total_supply'] is not None else 'unknown')
                     + '; CoinGecko label: ' + inert(r['coingecko_label'] or 'unknown') + '; not independently verified / независимо не проверено; not checked / не проверено')
        for ref in r['references']:
            lines.append('  - ' + link(ref['provider'] + ': ' + ref['url'], ref['url']))
    return lines
