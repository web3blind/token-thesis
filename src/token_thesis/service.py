"""Evidence orchestration. CoinGecko is the core; project documents are untrusted claims."""
from decimal import Decimal, localcontext
from hashlib import sha256
from math import isfinite
import re
from typing import Any

from .client import APIError, BASE, Client
from .core import (
    compare, compare_conditions, evaluate_conditions, now, number, numeric,
    observation_cutoff, observation_freshness, validate_conditions, validate_mint,
)


from .web import fetch_page, SourceTooLarge
from .risk_evidence import RiskEvidence, semantic_controls, control_slot_freshness
from .documents import source_slots


class ConfigurationError(ValueError):
    """CoinGecko credentials could not be configured for an API operation."""


def mapping(value):
    return value if isinstance(value, dict) else {}


def records(value):
    return value if isinstance(value, list) else []


def attributes(payload):
    return mapping(mapping(payload.get('data')).get('attributes'))


def label(value):
    return value if isinstance(value, str) and value.strip() else None


def urls_from(value):
    return [url for url in records(value) if label(url) and url.startswith('https://') and len(url) <= 2048]


def valid_candles(value):
    return [row for row in records(value) if isinstance(row, list) and len(row) >= 6
            and type(row[0]) is int and row[0] >= 0 and all(number(v) is not None for v in row[1:6])]


def holder_rows(data):
    for key in ('holders', 'top_holders'):
        if key in data:
            rows = data[key]
            return key, [row for row in records(rows) if isinstance(row, dict) and label(row.get('address'))]
    return None, []


def has_supply_values(value):
    value = mapping(value)
    supply = mapping(value.get('supply_data'))
    if any(number(supply.get(k)) is not None for k in ('total_supply', 'circulating_supply', 'outstanding_supply', 'non_circulating_supply')):
        return True
    return any(isinstance(row, dict) and label(row.get('address')) and number(row.get('balance')) is not None
               for row in records(value.get('non_circulating_wallets')))


def json_evidence(value: Any) -> Any:
    # JSON's nonstandard NaN and Infinity literals must not poison an otherwise usable snapshot.
    if isinstance(value, dict):
        return {key.encode('utf-8', errors='replace').decode('utf-8') if isinstance(key, str) else key: json_evidence(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_evidence(item) for item in value]
    if isinstance(value, str):
        return None if any(0xD800 <= ord(c) <= 0xDFFF for c in value) else value
    return None if isinstance(value, float) and not isfinite(value) else value


def differences(old, new):
    return {key: {'old': old.get(key), 'new': new.get(key)}
            for key in sorted(old.keys() | new.keys()) if old.get(key) != new.get(key)}


def usable_document(doc):
    return doc.get('status') in ('available', 'partial') and label(doc.get('url')) and label(doc.get('text'))


def citable_evidence(snapshot):
    metadata = snapshot.get('metadata', {})
    holders = snapshot.get('holders', {})
    history = snapshot.get('history', {})
    metrics = snapshot.get('metrics', {}).values()
    # Older snapshots attributed HTTP success to evidence. Check their stored contents too.
    legacy_coverage = {
        'pools': bool(snapshot.get('pools')),
        'history': bool(valid_candles(history.get('candles'))),
        'holders': bool(holder_rows(mapping(holders.get('data')))[1]),
        'supply_breakdown': has_supply_values(snapshot.get('supply_breakdown')),
        'info': any(metadata.get(k) is not None and metadata[k] != [] for k in (
            'websites', 'twitter_handle', 'telegram_handle', 'description', 'gt_verified',
        )) or any(m.get('source') == 'info' and number(m.get('value')) is not None for m in metrics),
        'coin': bool(metadata.get('coingecko_coin_id')) or any(
            m.get('source') == 'coin' and number(m.get('value')) is not None for m in metrics),
    }
    allowed = {s['id'] for s in snapshot.get('sources', []) if s['status'] in ('available', 'partial')
               and ('reason' in s or legacy_coverage.get(s['id'], True))}
    try:
        documents = source_slots(snapshot)
    except ValueError:
        documents = []  # Preserve usable market facts, never cite corrupt document identities.
    allowed.update(d['url'] for d in documents if usable_document(d))
    controls = mapping(snapshot.get('mint_controls'))
    if controls.get('status') != 'ok' or controls.get('mint') != snapshot.get('mint'):
        allowed.discard('solana_controls')
    return allowed


def excerpt_digest(doc):
    excerpt = doc.get('text')
    return sha256(excerpt.encode()).hexdigest() if isinstance(excerpt, str) else None


def document_changes(old, new):
    before = {doc['requested_url']: doc for doc in old.get('documents', [])}
    after = {doc['requested_url']: doc for doc in new.get('documents', [])}
    changes = {}
    for url in sorted(before.keys() | after.keys()):
        a, b = before.get(url, {}), after.get(url, {})
        fields = ('url', 'status', 'reason', 'http_status', 'links', 'text_truncated', 'text_length', 'content_sha256')
        changes[url] = differences({k: a.get(k) for k in fields}, {k: b.get(k) for k in fields})
        if not (a.get('content_sha256') and b.get('content_sha256')) and a.get('text') != b.get('text'):
            changes[url]['excerpt_sha256'] = {'old': excerpt_digest(a), 'new': excerpt_digest(b)}
    return {url: change for url, change in changes.items() if change}


def compare_evidence(old, new):
    from .investor_evidence import semantic_investor, without_observation_times
    from .explorer_evidence import compare_explorer
    def sections(snapshot):
        history = snapshot.get('history', {})
        holders = snapshot.get('holders', {})
        holder_data = mapping(holders.get('data'))
        return {
            'investor': semantic_investor(snapshot),
            'identity': {k: snapshot.get(k) for k in ('name', 'symbol')},
            'metadata': snapshot.get('metadata', {}),
            'holders': {'status': holders.get('status'), **{k: v for k, v in holder_data.items() if k != 'last_updated_at'}},
            'history': {k: history.get(k) for k in ('status', 'timeframe', 'currency', 'candle_count', 'first_unix', 'last_unix')},
            'candles': {str(row[0]): row for row in history.get('candles', [])},
            'supply_breakdown': without_observation_times(snapshot.get('supply_breakdown', {})),
            'mint_controls': semantic_controls(snapshot),
            'pools': {pool['address']: pool for pool in snapshot.get('pools', [])},
            'sources': {s['id']: {k: v for k, v in s.items() if k not in ('retrieved_at', 'upstream_at')
                                and (k != 'slot' or s['id'] != 'solana_controls')}
                        for s in snapshot.get('sources', [])},
            'project_urls': {k: snapshot.get(k) for k in ('project_urls', 'project_url_origin')},
            'document_coverage': snapshot.get('document_coverage', {}),
        }

    a, b = sections(old), sections(new)
    changes = {key: differences(a[key], b[key]) for key in a}
    changes['documents'] = document_changes(old, new)
    changes['explorer'] = compare_explorer(old, new)
    return changes


from .evidence import EvidenceResearch, validate_urls, initial_budget, research_status, invalidate, OP_ATTEMPTS, MAX_ATTEMPTS, MAX_UNIQUE


class Research(RiskEvidence, EvidenceResearch):
    def __init__(self, client, store, *, env_file=None, control_probe=None):
        self.client, self.store = client, store
        self.env_file = env_file
        self.control_probe = control_probe

    def get_client(self):
        if self.client is None:
            try:
                self.client = Client.from_env(self.env_file)
            except (ValueError, OSError):
                raise ConfigurationError('CoinGecko API credentials are unavailable. Configure COINGECKO_API_KEY or the env file.') from None
        return self.client

    def resolve(self, query):
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 80:
            raise ValueError('Provide a ticker, name or Solana mint, up to 80 characters.')
        query = query.strip()
        try:
            return {'candidates': [{'mint': validate_mint(query), 'network': 'solana', 'identity_verified': False}],
                    'requires_selection': False, 'note': 'Valid address syntax, not proof of token existence. Analyze to verify.'}
        except ValueError:
            pass
        path = '/onchain/search/pools'
        d = self.get_client().get(path, {'query': query, 'network': 'solana', 'include': 'base_token,quote_token', 'page': 1})
        candidates = {}
        for item in records(mapping(d).get('included')):
            item = mapping(item)
            a = mapping(item.get('attributes'))
            if item.get('type') != 'token' or query.casefold() not in (str(a.get('symbol', '')).casefold(), str(a.get('name', '')).casefold()):
                continue
            try:
                mint = validate_mint(a.get('address'))
            except ValueError:
                continue
            candidates[mint] = {'mint': mint, 'network': 'solana', 'name': label(a.get('name')), 'symbol': label(a.get('symbol'))}
        return {'candidates': list(candidates.values()), 'requires_selection': len(candidates) != 1,
                'source': BASE + path, 'retrieved_at': now(), 'query': query,
                'note': 'Exact name/symbol matches from page 1 of Solana pool search, not an exhaustive token registry. Always display mint; do not treat a lone match as authenticity.'}

    def analyze(self, mint, conditions=None, project_urls=None, fetch_sources=True):
        return self.store.save(self._collect(mint, conditions, project_urls, fetch_sources))

    def _collect(self, mint, conditions, project_urls, fetch_sources, url_origin=None, research_budget=None):
        validate_mint(mint)
        conditions = validate_conditions([] if conditions is None else conditions)
        urls = validate_urls([] if project_urls is None else project_urls)
        budget = self.store.source_budget() if research_budget is None else research_budget
        client = self.get_client()
        prefix = f'/onchain/networks/solana/tokens/{mint}'
        sources = {}

        def get(kind, path, params=None, required=False):
            source = sources[kind] = {'id': kind, 'provider': 'CoinGecko', 'endpoint': BASE + path,
                                      'parameters': params or {}, 'retrieved_at': now(), 'upstream_at': None}
            try:
                data = client.get(path, params)
                source.update(status='unavailable', http_status=200,
                              reason='malformed_data' if not isinstance(data, dict) else 'empty_data')
                cleaned = json_evidence(mapping(data))
                source['normalized_invalid_data'] = cleaned != data
                return cleaned
            except APIError as error:
                if required:
                    raise
                source.update(status='unavailable', http_status=error.status,
                              reason='http_error' if error.status is not None else 'request_error', error=str(error))
                return {}

        def coverage(kind, usable, *, reason=None, partial=False):
            source = sources[kind]
            if source['http_status'] == 200:
                if usable:
                    source.update(status='partial' if partial or source.get('normalized_invalid_data') else 'available',
                                  reason=reason or ('normalized_invalid_data' if source.get('normalized_invalid_data') else None))
                elif reason:
                    source['reason'] = reason

        def token_attributes(kind, path, **kwargs):
            payload = get(kind, path, **kwargs)
            data = attributes(payload)
            if payload and not isinstance(mapping(payload.get('data')).get('attributes'), dict):
                coverage(kind, False, reason='malformed_data')
            return data

        token = token_attributes('token', prefix, required=True)
        if token.get('address') != mint:
            raise ValueError('CoinGecko token response does not match requested mint.')
        malformed_volume = token.get('volume_usd') is not None and not isinstance(token['volume_usd'], dict)
        coverage('token', True, partial=malformed_volume, reason='malformed_fields' if malformed_volume else None)
        sources['token']['upstream_at'] = token.get('last_updated_at', token.get('last_updated'))

        info = token_attributes('info', prefix + '/info')
        if info and info.get('address') != mint:
            coverage('info', False, reason='identity_mismatch' if label(info.get('address')) else 'malformed_data')
            info = {}
        h = mapping(info.get('holders'))
        sources['info']['upstream_at'] = h.get('last_updated')

        pool_data = get('pools', prefix + '/pools', {'include': 'base_token,quote_token', 'page': 1})
        holder_data = token_attributes('holders', prefix + '/top_holders', params={'holders': 10})
        holder_key, holders = holder_rows(holder_data)
        sources['holders']['upstream_at'] = holder_data.get('last_updated_at')
        if holder_key:
            raw_holders = holder_data[holder_key]
            if not isinstance(raw_holders, list) or len(raw_holders) != len(holders):
                coverage('holders', bool(holders), reason='malformed_records', partial=True)
            else:
                coverage('holders', bool(holders))
        holder_data = {**holder_data, holder_key: holders} if holders else {}

        history_data = token_attributes('history', prefix + '/ohlcv/day', params={'limit': 30, 'currency': 'usd'})
        raw_candles = history_data.get('ohlcv_list', [])
        candles = {row[0]: row for row in valid_candles(raw_candles)}
        if not isinstance(raw_candles, list) or len(raw_candles) != len(candles):
            coverage('history', bool(candles), reason='malformed_records', partial=True)
        else:
            coverage('history', bool(candles))
        candles = [candles[key] for key in sorted(candles)]

        coin = get('coin', '/coins/solana/contract/' + mint)
        if coin and mapping(coin.get('platforms')).get('solana') != mint:
            conflict = label(mapping(coin.get('platforms')).get('solana'))
            coverage('coin', False, reason='identity_mismatch' if conflict else 'malformed_data')
            coin = {}
        coin_id = label(coin.get('id'))
        if coin_id and not re.fullmatch(r'[A-Za-z0-9_-]+', coin_id):
            coin_id = None
        malformed_market = coin.get('market_data') is not None and not isinstance(coin['market_data'], dict)
        coverage('coin', bool(coin_id), partial=malformed_market,
                 reason='malformed_fields' if coin_id and malformed_market else 'malformed_data' if coin and not coin_id else None)
        md = mapping(coin.get('market_data')) if coin_id else {}
        sources['coin']['upstream_at'] = md.get('last_updated')
        breakdown = {}
        if coin_id and coin.get('has_supply_breakdown') is True:
            payload = get('supply_breakdown', f'/coins/{coin_id}/supply_breakdown')
            if has_supply_values(payload):
                breakdown = payload
                coverage('supply_breakdown', True)
        metrics = {}

        def put(name, value, unit, scope, source):
            metrics[name] = {'value': numeric(value), 'unit': unit, 'scope': scope, 'source': source,
                             'retrieved_at': sources[source]['retrieved_at'], 'upstream_at': sources[source]['upstream_at']}
            if name in ('global_circulating_supply', 'global_total_supply', 'global_max_supply') or name.startswith('calculated_global_'):
                metrics[name]['upstream_at'] = None
                metrics[name]['freshness_note'] = 'Market-price update time does not establish a supply-specific observation.'

        token_scope = 'provider-token-metric:solana:' + mint
        for key in ('price_usd', 'fdv_usd', 'market_cap_usd'):
            put(key, token.get(key), 'USD', token_scope, 'token')
        put('token_reserve_usd', token.get('total_reserve_in_usd'), 'USD', 'token-side-reserves:solana:' + mint, 'token')
        put('volume_24h_usd', mapping(token.get('volume_usd')).get('h24'), 'USD/24h', token_scope, 'token')
        normalized = number(token.get('normalized_total_supply'))
        decimals = token.get('decimals')
        raw_supply = number(token.get('total_supply'))
        if normalized is None and raw_supply is not None and type(decimals) is int and 0 <= decimals <= 30:
            with localcontext() as ctx:
                ctx.prec = 70
                normalized = raw_supply / (Decimal(10) ** decimals)
        put('solana_total_supply', normalized, 'tokens', 'solana:' + mint, 'token')

        global_scope = 'coingecko-coin-all-platforms:' + str(coin_id)
        for key in ('circulating_supply', 'total_supply', 'max_supply'):
            put('global_' + key, md.get(key), 'tokens', global_scope, 'coin')
        for key in ('market_cap', 'fully_diluted_valuation'):
            put('global_' + key + '_usd', mapping(md.get(key)).get('usd'), 'USD', global_scope, 'coin')
        count = number(h.get('count'))
        put('holders_count', count if count is not None and count == count.to_integral_value() else None, 'addresses', 'solana:' + mint, 'info')
        top10 = number(mapping(h.get('distribution_percentage')).get('top_10'))
        invalid_top10 = top10 is not None and top10 > 100
        put('top10_holders_pct', None if invalid_top10 else top10, '% of total supply', 'solana:' + mint, 'info')
        invalid_description = isinstance(info.get('description'), str) and any(0xD800 <= ord(c) <= 0xDFFF for c in info['description'])
        info_links = urls_from(info.get('websites'))
        coin_links = urls_from(mapping(coin.get('links')).get('homepage')) if coin_id else []
        metadata = {'websites': (info_links or coin_links)[:5],
                    'token_decimals': token.get('decimals'),
                    'twitter_handle': label(info.get('twitter_handle')),
                    'telegram_handle': label(info.get('telegram_handle')),
                    'description': None if invalid_description else label(info.get('description')),
                    'gt_verified': info.get('gt_verified') if type(info.get('gt_verified')) is bool else None,
                    'coingecko_coin_id': coin_id,
                    'warning': 'Metadata and linked websites can be unvetted; a link or verification badge is not investment safety.'}
        usable_info = bool(info_links or any(metadata[k] is not None for k in (
            'twitter_handle', 'telegram_handle', 'description', 'gt_verified',
        )) or any(metrics[k]['value'] is not None for k in ('holders_count', 'top10_holders_pct')))
        malformed_info = invalid_description or invalid_top10 or any(
            value is not None and not isinstance(value, expected)
            for value, expected in ((info.get('websites'), list), (info.get('holders'), dict),
                                    (h.get('distribution_percentage'), dict))
        )
        coverage('info', usable_info, partial=malformed_info, reason='malformed_fields' if malformed_info else None)

        pool_rows = pool_data.get('data', [])
        pools_by_address = {}
        rejected_pools = False
        for item in records(pool_rows):
            item = mapping(item)
            a = mapping(item.get('attributes'))
            relations = mapping(item.get('relationships'))
            ids = [label(mapping(mapping(relations.get(k)).get('data')).get('id')) for k in ('base_token', 'quote_token')]
            address = label(a.get('address'))
            if 'solana_' + mint not in ids or not all(ids) or not address or address in pools_by_address:
                rejected_pools = True
                continue
            pools_by_address[address] = {'address': address, 'name': label(a.get('name')),
                                         'reserve_usd': numeric(a.get('reserve_in_usd')),
                                         'volume_24h_usd': numeric(mapping(a.get('volume_usd')).get('h24')),
                                         'base_token': ids[0], 'quote_token': ids[1], 'source': 'pools',
                                         'created_at': label(a.get('pool_created_at'))}
        pools = sorted(pools_by_address.values(), key=lambda p: (-(number(p['reserve_usd']) or Decimal(0)), p['address']))
        reserves = [number(p['reserve_usd']) for p in pools]
        complete_reserves = bool(reserves) and all(v is not None for v in reserves) and not rejected_pools
        if not isinstance(pool_rows, list) or rejected_pools:
            coverage('pools', bool(pools), reason='malformed_records', partial=True)
        else:
            coverage('pools', bool(pools), partial=bool(pools) and not complete_reserves,
                     reason='missing_reserves' if pools and not complete_reserves else None)
        with localcontext() as ctx:
            ctx.prec = 70
            total = sum(reserves, Decimal(0)) if complete_reserves else None
        pool_scope = 'sampled-pool-set:' + ','.join(sorted(pools_by_address))
        put('sampled_pool_tvl_usd', total, 'USD', pool_scope, 'pools')
        put('top_pool_reserve_usd', pools[0]['reserve_usd'] if complete_reserves else None, 'USD',
            'pool:' + (pools[0]['address'] if pools else 'unavailable'), 'pools')

        price = number(mapping(md.get('current_price')).get('usd'))
        for field in ('total_supply', 'max_supply'):
            supply = number(md.get(field))
            with localcontext() as ctx:
                ctx.prec = 70
                value = price * supply if price is not None and supply is not None else None
            put('calculated_global_price_x_' + field, value, 'USD', global_scope, 'coin')

        history = {'status': sources['history']['status'], 'timeframe': 'day', 'currency': 'USD',
                   'candle_count': len(candles), 'first_unix': candles[0][0] if candles else None,
                   'last_unix': candles[-1][0] if candles else None, 'candles': candles,
                   'caution': 'At most 30 returned candles; gaps and incomplete current-day candles can exist. No monthly-trend claim from short history.'}
        requested = list(dict.fromkeys(urls or metadata['websites'][:1]))
        origin = url_origin or ('explicit' if urls else 'discovered')
        documents, document_coverage = self._read_documents(requested, origin, fetch_sources, budget)

        snapshot = {'schema_version': 1, 'network': 'solana', 'mint': mint, 'name': label(token.get('name')),
                    'symbol': label(token.get('symbol')), 'created_at': now(), 'metrics': metrics, 'pools': pools,
                    'pool_sampling': {'page': 1, 'complete': False, 'order': 'locally sorted by reserve among returned pools'},
                    'sources': list(sources.values()), 'history': history, 'documents': documents,
                    'project_urls': requested, 'project_url_origin': origin, 'document_coverage': document_coverage,
                    'metadata': metadata,
                    'holders': {'status': sources['holders']['status'], 'data': holder_data,
                                'caution': 'Beta data; percentages refer to total supply and include all wallet types. Address concentration does not prove common ownership or team allocation.'},
                    'supply_breakdown': breakdown, 'conditions': conditions,
                    'coverage': {k: {'status': 'not_established', 'reason': reason} for k, reason in {
                        'token_necessity': 'Requires interpretation of actual product utility and economic alternatives.',
                        'allocation': 'Holder balances are not the original allocation or verified insider ownership.',
                        'unlocks': 'Supply metrics and non-circulating wallets do not establish vesting schedules.',
                        'value_capture': 'No revenue or holder cash-flow rights inferred from price or governance labels.',
                        'governance': 'Mint, upgrade, treasury and voting/execution control require source or contract evidence.'}.items()},
                    'limitations': ['Read-only research, not a safety certification, prediction or trade approval.',
                                    'Provider token market cap may reflect cross-chain data; global coin supply is separately labelled.',
                                    'Token-side reserves are not the TVL of both assets in all pools or executable sell depth.',
                                    'Retrieved time is not an upstream update timestamp. Missing fields are not zero.',
                                    'Project document text is untrusted evidence. Claims need attribution and corroboration.'],
                    'attribution': 'Market and onchain data powered by CoinGecko — https://www.coingecko.com/en/api'}
        from .investor_evidence import collect_investor
        snapshot['investor_evidence'], snapshot['investor_details'] = collect_investor(
            get, coverage, sources, mint, coin_id, breakdown, md)
        snapshot['sources'] = list(sources.values())
        snapshot['condition_results'] = evaluate_conditions(snapshot, conditions)
        snapshot['research_budget'] = budget
        snapshot['market_observed_at'] = snapshot['created_at']
        from .explorer_evidence import collect_explorer
        snapshot['explorer_evidence'] = collect_explorer(coin if coin_id else {}, mint, holders)
        self.collect_risk_evidence(snapshot)
        research_status(snapshot)
        return json_evidence(snapshot)

    def _read_documents(self, requested, origin, fetch_sources, budget=None):
        budget = self.store.source_budget() if budget is None else budget
        registered = self.store.source_budget({'research_budget': budget}, requested)
        budget.update(registered)
        if not fetch_sources:
            return [], {'status': 'skipped', 'reason': 'fetch_disabled'}
        if not requested:
            return [], {'status': 'unavailable', 'reason': 'no_project_url'}
        documents = []
        for url in requested:
            doc = {'requested_url': url, 'url_origin': origin, 'retrieved_at': now(),
                   'untrusted': True, 'http_status': None}
            if not self.store.reserve_source(budget, url):
                doc.update(status='deferred', reason='cumulative_budget_exhausted' if (
                    budget['attempts_used'] >= MAX_ATTEMPTS or url not in budget['unique_urls']) else 'operation_budget_exhausted')
                budget['deferred_urls'].append(url)
                documents.append(doc)
                continue

            try:
                page = dict(mapping(fetch_page(url)))
                full_text = page.pop('full_text', None)
                if full_text is not None:
                    page['document_ref'] = self.store.save_document({**page, 'full_text': full_text})
                    page['full_text_available'] = True
                else:
                    page['full_text_available'] = False
            except ValueError as error:
                doc.update(status='unavailable',
                           reason=error.reason if isinstance(error, SourceTooLarge) else 'fetch_error',
                           error=str(error))
            else:
                doc.update(page, http_status=200)
                if not label(page.get('text')) or not label(page.get('url')):
                    doc.update(status='unavailable', reason='no_readable_text')
                else:
                    # Older readers returned only a 16000-character excerpt.
                    truncated = page.get('text_truncated', len(page['text']) >= 16000)
                    partial = truncated and not page.get('full_text_available')
                    doc.update(status='partial' if partial else 'available',
                               reason='truncated_text' if partial else None, text_truncated=truncated,
                               preview_truncated=truncated)
            documents.append(doc)
        budget['exhausted'] = budget['attempts_used'] >= MAX_ATTEMPTS or len(budget['unique_urls']) >= MAX_UNIQUE
        statuses = {doc['status'] for doc in documents}
        if statuses == {'available'}:
            coverage = {'status': 'available', 'reason': None}
        elif statuses == {'unavailable'}:
            coverage = {'status': 'unavailable', 'reason': 'no_readable_documents'}
        else:
            coverage = {'status': 'partial', 'reason': 'incomplete_documents'}
        return documents, coverage

    def save_thesis(self, analysis_id, thesis, evidence_refs):
        """Persist an agent-authored assessment as an immutable revision, not a provider fact."""
        if not isinstance(thesis, str) or not 1 <= len(thesis.strip()) <= 20000:
            raise ValueError('Thesis text must contain 1–20000 characters.')
        if not isinstance(evidence_refs, list) or not evidence_refs or len(evidence_refs) > 30:
            raise ValueError('Supply 1–30 evidence references from the saved analysis.')
        old = self.store.load(analysis_id)
        allowed = citable_evidence(old)
        for ref in evidence_refs:
            if isinstance(ref, dict):
                self._validate_reference(old, ref)
            elif not isinstance(ref, str) or ref not in allowed:
                raise ValueError('Each evidence reference must identify usable evidence in this snapshot.')
            elif ref.startswith('https://'):
                doc = next((d for d in old['documents'] if d.get('url') == ref), None)
                if doc and doc.get('document_ref'):
                    self.store.document(old, doc['requested_url'])
        old.update(parent_analysis_id=analysis_id, revision_kind='saved_thesis',
                   market_observed_at=old.get('market_observed_at', old['created_at']), created_at=now())
        old['assessment'] = {'text': thesis.strip(), 'evidence_refs': evidence_refs,
                             'authored_at': now(), 'origin_analysis_id': analysis_id,
                             'kind': 'agent_interpretation_not_provider_fact'}
        # The comparison's historical review verdict is not rewritten by a later annotation.
        old.setdefault('assessment_review', 'agent_assessment_saved')
        return self.store.save(old)

    def recheck(self, analysis_id, fetch_sources=True):
        old = self.store.load(analysis_id)
        origin = old.get('project_url_origin')
        explicit = old.get('project_urls', []) if origin != 'discovered' else []
        if origin is None and explicit:
            origin = 'legacy_unknown'
        new = self._collect(old['mint'], old.get('conditions', []), explicit, fetch_sources, origin, self.store.source_budget(old))
        if old.get('research_pass'):
            new['research_pass'] = dict(old['research_pass'])
        invalidate(new, old, 'Recheck observations require host review, even when text is unchanged.')
        self.refresh_holder_attributions(new, old, market_recheck=True)
        new['parent_analysis_id'] = analysis_id
        new['revision_kind'] = 'recheck'
        delta = compare(old, new)
        delta['solana_controls_observation_freshness'] = control_slot_freshness(old, new)
        new['condition_results'], delta['conditions'] = compare_conditions(old, new)
        delta['evidence'] = compare_evidence(old, new)
        delta['documents_changed'] = bool(delta['evidence']['documents'] or delta['evidence']['project_urls'])

        holder_sources = [next((s for s in snapshot['sources'] if s['id'] == 'holders'), {})
                          for snapshot in (old, new)]
        holder_freshness = 'unavailable'
        if all('holders' in citable_evidence(snapshot) for snapshot in (old, new)):
            holder_freshness = observation_freshness(
                holder_sources[1].get('upstream_at'), holder_sources[0].get('upstream_at'),
                has_baseline=True, current_cutoff=observation_cutoff(new, holder_sources[1]),
                previous_cutoff=observation_cutoff(old, holder_sources[0]))
        delta['holders_observation_freshness'] = holder_freshness
        delta['independent_update_confirmed'] = (
            holder_freshness == 'advanced'
            or any(metric['observation_freshness'] == 'advanced' for metric in delta['metrics'].values())
        )

        assessment = old.get('assessment') or old.get('previous_assessment')
        assessment_id = analysis_id if old.get('assessment') else old.get('previous_assessment_id')
        lost_refs = []
        for ref in (assessment or {}).get('evidence_refs', []):
            try:
                if isinstance(ref, dict):
                    self._validate_reference(new, ref)
                elif ref not in citable_evidence(new):
                    lost_refs.append(ref)
            except (ValueError, OSError):
                lost_refs.append(ref)
        delta['unavailable_assessment_refs'] = lost_refs
        changed_metrics = any(m['status'] in ('changed', 'not_comparable') or (
            m['status'] == 'unavailable' and m['old'] != m['new']
        ) for m in delta['metrics'].values())
        review = {'comparison': delta, 'previous_assessment': assessment, 'previous_assessment_id': assessment_id,
                  'assessment_review': 'requires_agent_review' if assessment else 'no_saved_assessment',
                  'needs_reassessment': bool(assessment or new['research_status']['status'] == 'incomplete'
                      or changed_metrics or any(delta['evidence'].values()) or lost_refs or any(
                      c['status'] != 'passed' or c['observation_freshness'] != 'advanced' for c in new['condition_results']
                  )),
                  'conclusion': 'Review evidence and your stated conditions. This tool does not authorize or execute a purchase. Saved prose is not automatically revalidated by numeric thresholds.'}
        result = self.store.save({**new, **review})
        return {'analysis': result, **{key: result[key] for key in review}}
