"""Evidence orchestration. CoinGecko is the core; project documents are untrusted claims."""
from decimal import Decimal, localcontext
from urllib.parse import urlsplit
from .client import APIError, BASE
from .core import now, number, numeric, validate_mint, validate_conditions, evaluate_conditions, compare
from .web import fetch_page


class Research:
    def __init__(self, client, store):
        self.client, self.store = client, store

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
        d = self.client.get(path, {'query': query, 'network': 'solana', 'include': 'base_token,quote_token', 'page': 1})
        candidates = {}
        for item in d.get('included', []):
            a = item.get('attributes', {})
            if item.get('type') != 'token' or query.casefold() not in (str(a.get('symbol', '')).casefold(), str(a.get('name', '')).casefold()):
                continue
            try:
                mint = validate_mint(a.get('address'))
            except ValueError:
                continue
            candidates[mint] = {'mint': mint, 'network': 'solana', 'name': a.get('name'), 'symbol': a.get('symbol')}
        return {'candidates': list(candidates.values()), 'requires_selection': len(candidates) != 1,
                'source': BASE + path, 'retrieved_at': now(), 'query': query,
                'note': 'Exact name/symbol matches from page 1 of Solana pool search, not an exhaustive token registry. Always display mint; do not treat a lone match as authenticity.'}

    def analyze(self, mint, conditions=None, project_urls=None, fetch_sources=True):
        validate_mint(mint)
        conditions = validate_conditions(conditions or [])
        urls = project_urls or []
        if not isinstance(urls, list) or len(urls) > 3 or any(not isinstance(u, str) or len(u) > 2048 for u in urls):
            raise ValueError('Supply at most 3 HTTPS project source URLs.')
        prefix = f'/onchain/networks/solana/tokens/{mint}'
        sources = []

        def get(kind, path, params=None, required=False):
            source = {'id': kind, 'provider': 'CoinGecko', 'endpoint': BASE + path,
                      'parameters': params or {}, 'retrieved_at': now(), 'upstream_at': None}
            try:
                data = self.client.get(path, params)
                source.update(status='available', http_status=200)
            except APIError as e:
                source.update(status='unavailable', http_status=e.status, error=str(e))
                if required:
                    raise
                data = {}
            sources.append(source)
            return data

        token = get('token', prefix, required=True).get('data', {}).get('attributes', {})
        if token.get('address') != mint:
            raise ValueError('CoinGecko token response does not match requested mint.')
        info = get('info', prefix + '/info').get('data', {}).get('attributes', {})
        if info and info.get('address') != mint:
            raise ValueError('CoinGecko metadata response does not match requested mint.')
        pool_data = get('pools', prefix + '/pools', {'include': 'base_token,quote_token', 'page': 1})
        holder_data = get('holders', prefix + '/top_holders', {'holders': 10}).get('data', {}).get('attributes', {})
        candles = get('history', prefix + '/ohlcv/day', {'limit': 30, 'currency': 'usd'}).get('data', {}).get('attributes', {}).get('ohlcv_list', [])
        coin = get('coin', '/coins/solana/contract/' + mint)
        if coin and coin.get('platforms', {}).get('solana') != mint:
            raise ValueError('CoinGecko coin identity does not match requested mint.')
        coin_id = coin.get('id')
        breakdown = {}
        if coin.get('has_supply_breakdown') and isinstance(coin_id, str):
            breakdown = get('supply_breakdown', f'/coins/{coin_id}/supply_breakdown')
        md = coin.get('market_data') or {}
        src = {s['id']: s for s in sources}
        if 'coin' in src:
            src['coin']['upstream_at'] = md.get('last_updated') or coin.get('last_updated')
        if 'holders' in src:
            src['holders']['upstream_at'] = holder_data.get('last_updated_at')
        if 'info' in src:
            src['info']['upstream_at'] = (info.get('holders') or {}).get('last_updated')
        metrics = {}

        def put(name, value, unit, scope, source):
            metrics[name] = {'value': numeric(value), 'unit': unit, 'scope': scope, 'source': source,
                             'retrieved_at': src[source]['retrieved_at'], 'upstream_at': src[source]['upstream_at']}

        token_scope = 'provider-token-metric:solana:' + mint
        for key in ('price_usd', 'fdv_usd', 'market_cap_usd'):
            put(key, token.get(key), 'USD', token_scope, 'token')
        put('token_reserve_usd', token.get('total_reserve_in_usd'), 'USD', 'token-side-reserves:solana:' + mint, 'token')
        put('volume_24h_usd', (token.get('volume_usd') or {}).get('h24'), 'USD/24h', token_scope, 'token')
        normalized = number(token.get('normalized_total_supply'))
        if normalized is None and number(token.get('total_supply')) is not None and isinstance(token.get('decimals'), int) and 0 <= token['decimals'] <= 30:
            with localcontext() as ctx:
                ctx.prec = 70
                normalized = number(token['total_supply']) / (Decimal(10) ** token['decimals'])
        put('solana_total_supply', normalized, 'tokens', 'solana:' + mint, 'token')
        global_scope = 'coingecko-coin-all-platforms:' + str(coin_id)
        for key in ('circulating_supply', 'total_supply', 'max_supply'):
            put('global_' + key, md.get(key), 'tokens', global_scope, 'coin')
        for key in ('market_cap', 'fully_diluted_valuation'):
            put('global_' + key + '_usd', (md.get(key) or {}).get('usd'), 'USD', global_scope, 'coin')
        h = info.get('holders') or {}
        put('holders_count', h.get('count'), 'addresses', 'solana:' + mint, 'info')
        put('top10_holders_pct', (h.get('distribution_percentage') or {}).get('top_10'), '% of total supply', 'solana:' + mint, 'info')
        pools = []
        for item in pool_data.get('data', []):
            a = item.get('attributes', {})
            relations = item.get('relationships', {})
            ids = [(relations.get(k) or {}).get('data', {}).get('id') for k in ('base_token', 'quote_token')]
            if 'solana_' + mint not in ids or not a.get('address'):
                continue
            pools.append({'address': a['address'], 'name': a.get('name'), 'reserve_usd': numeric(a.get('reserve_in_usd')),
                          'volume_24h_usd': numeric((a.get('volume_usd') or {}).get('h24')),
                          'base_token': ids[0], 'quote_token': ids[1], 'source': 'pools', 'created_at': a.get('pool_created_at')})
        pools.sort(key=lambda p: number(p['reserve_usd']) or Decimal(0), reverse=True)
        reserves = [number(x['reserve_usd']) for x in pools]
        valid_reserves = [v for v in reserves if v is not None]
        total = sum(valid_reserves, Decimal(0)) if reserves and len(valid_reserves) == len(reserves) else None
        pool_scope = 'sampled-pool-set:' + ','.join(sorted(x['address'] for x in pools))
        put('sampled_pool_tvl_usd', total, 'USD', pool_scope, 'pools')
        put('top_pool_reserve_usd', pools[0]['reserve_usd'] if pools else None, 'USD', 'pool:' + (pools[0]['address'] if pools else 'unavailable'), 'pools')
        # FDV denominator comparison is calculated, not silently equated to provider FDV.
        price = number(md.get('current_price', {}).get('usd'))
        for field in ('total_supply', 'max_supply'):
            supply = number(md.get(field))
            with localcontext() as ctx:
                ctx.prec = 70
                value = price * supply if price is not None and supply is not None else None
            put('calculated_global_price_x_' + field, value, 'USD', global_scope, 'coin')
        candles = [x for x in candles if isinstance(x, list) and len(x) >= 6 and isinstance(x[0], int)]
        candles.sort(key=lambda x: x[0])
        history = {'status': 'available' if candles else 'unavailable', 'timeframe': 'day', 'currency': 'USD',
                   'candle_count': len(candles), 'first_unix': candles[0][0] if candles else None,
                   'last_unix': candles[-1][0] if candles else None, 'candles': candles,
                   'caution': 'At most 30 returned candles; gaps and incomplete current-day candles can exist. No monthly-trend claim from short history.'}
        links = info.get('websites') or (coin.get('links') or {}).get('homepage') or []
        links = [u for u in links if isinstance(u, str) and u][:5]
        documents = []
        requested = list(dict.fromkeys(urls or links[:1]))
        if fetch_sources:
            for url in requested[:3]:
                doc = {'requested_url': url, 'retrieved_at': now(), 'untrusted': True}
                try:
                    doc.update(fetch_page(url), status='available')
                except ValueError as e:
                    doc.update(status='unavailable', error=str(e))
                documents.append(doc)
        snapshot = {'schema_version': 1, 'network': 'solana', 'mint': mint, 'name': token.get('name'),
                    'symbol': token.get('symbol'), 'created_at': now(), 'metrics': metrics, 'pools': pools,
                    'pool_sampling': {'page': 1, 'complete': False, 'order': 'locally sorted by reserve among returned pools'},
                    'sources': sources, 'history': history, 'documents': documents, 'project_urls': requested,
                    'metadata': {'websites': links, 'twitter_handle': info.get('twitter_handle'),
                                 'telegram_handle': info.get('telegram_handle'), 'description': info.get('description'),
                                 'gt_verified': info.get('gt_verified'), 'coingecko_coin_id': coin_id,
                                 'warning': 'Metadata and linked websites can be unvetted; a link or verification badge is not investment safety.'},
                    'holders': {'status': 'available' if holder_data else 'unavailable', 'data': holder_data,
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
        snapshot['condition_results'] = evaluate_conditions(snapshot, conditions)
        return self.store.save(snapshot)

    def save_thesis(self, analysis_id, thesis, evidence_refs):
        """Persist an agent-authored assessment as an immutable revision, not a provider fact."""
        if not isinstance(thesis, str) or not 1 <= len(thesis.strip()) <= 20000:
            raise ValueError('Thesis text must contain 1–20000 characters.')
        if not isinstance(evidence_refs, list) or not evidence_refs or len(evidence_refs) > 30:
            raise ValueError('Supply 1–30 evidence references from the saved analysis.')
        old = self.store.load(analysis_id)
        allowed = {s['id'] for s in old['sources'] if s['status'] == 'available'}
        allowed.update(d['url'] for d in old.get('documents', []) if d.get('status') == 'available')
        if any(not isinstance(ref, str) or ref not in allowed for ref in evidence_refs):
            raise ValueError('Each evidence reference must identify an available source in this snapshot.')
        old['assessment'] = {'text': thesis.strip(), 'evidence_refs': evidence_refs,
                             'authored_at': now(), 'origin_analysis_id': analysis_id,
                             'kind': 'agent_interpretation_not_provider_fact'}
        return self.store.save(old)

    def recheck(self, analysis_id, fetch_sources=True):
        old = self.store.load(analysis_id)
        new = self.analyze(old['mint'], old.get('conditions', []), old.get('project_urls', []), fetch_sources)
        delta = compare(old, new)
        previous = old.get('condition_results', [])
        for i, current in enumerate(new['condition_results']):
            delta.setdefault('conditions', []).append({'previous_status': previous[i]['status'] if i < len(previous) else 'unknown', **current})
        incomplete = any(s['status'] != 'available' for s in new['sources'])
        changed = any(v['status'] != 'unchanged' for v in delta['metrics'].values()) or delta['pool_set_changed']
        def doc_values(s):
            return {d['requested_url']: (d['status'], d.get('text')) for d in s.get('documents', [])}
        delta['documents_changed'] = doc_values(old) != doc_values(new)
        delta['independent_update_confirmed'] = any(
            a.get('upstream_at') and b.get('upstream_at') and a['upstream_at'] != b['upstream_at']
            for k, a in old['metrics'].items() if (b := new['metrics'].get(k)))
        uncertain_conditions = any(not new['metrics'].get(c['metric'], {}).get('upstream_at') for c in new['condition_results'])
        return {'analysis': new, 'comparison': delta,
                'previous_assessment': old.get('assessment'),
                'assessment_review': 'requires_agent_review' if old.get('assessment') else 'no_saved_assessment',
                'needs_reassessment': changed or incomplete or delta['documents_changed'] or uncertain_conditions or any(c['status'] != 'passed' for c in new['condition_results']),
                'conclusion': 'Review evidence and your stated conditions; this tool does not authorize or execute a purchase. Saved prose is not automatically revalidated by numeric thresholds.'}
