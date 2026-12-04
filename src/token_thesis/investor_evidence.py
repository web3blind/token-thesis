"""Bounded provider observations, not ownership, adoption or execution guarantees."""
from datetime import datetime, timezone
from decimal import Decimal
from collections import Counter


def mapping(value):
    return value if isinstance(value, dict) else {}


def timestamp(value):
    if not isinstance(value, str) or len(value) > 64:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        offset = parsed.utcoffset()
        if offset is None or offset.total_seconds() != 0:
            return None
        return parsed if parsed <= datetime.now(timezone.utc) else None
    except (ValueError, OverflowError):
        return None


def holders_history(payload, mint, coin_id):
    data = mapping(payload.get('data'))
    token = mapping(mapping(payload.get('meta')).get('token'))
    raw = mapping(data.get('attributes')).get('token_holders_list')
    result = {'status': 'unavailable', 'requested_days': '30', 'requested_granularity': 'daily',
              'complete_requested_window': False, 'warning': 'Beta; observed addresses, not people or adoption. Sparse/short history is not a full monthly trend.'}
    details = {'data_id': data.get('id'), 'meta': payload.get('meta'),
               'raw_points': raw[:400] if isinstance(raw, list) else raw,
               'received_count': len(raw) if isinstance(raw, list) else None,
               'bound': 400, 'truncated': isinstance(raw, list) and len(raw) > 400}
    if (data.get('type') != 'token_holders_snapshot' or token.get('address') != mint
            or (coin_id and token.get('coingecko_coin_id') not in (None, '', coin_id))):
        result['reason'] = 'identity_mismatch'
        return result, details
    if not isinstance(raw, list) or not raw or len(raw) > 400:
        result['reason'] = 'missing_or_excess_points'
        return result, details
    points, invalid, conflicts = {}, 0, False
    for row in raw:
        if not isinstance(row, list) or len(row) != 2 or type(row[1]) is not int or row[1] < 0:
            invalid += 1
            continue
        instant = timestamp(row[0])
        if instant is None:
            invalid += 1
            continue
        if instant in points and points[instant][1] != row[1]:
            conflicts = True
        points[instant] = row
    details['points'] = [points[key] for key in sorted(points)]
    if not points or conflicts or invalid:
        result.update(reason='conflicting_duplicates' if conflicts else 'invalid_points', invalid_count=invalid)
        return result, details
    dates = sorted(points)
    first, last = points[dates[0]], points[dates[-1]]
    change = last[1] - first[1]
    result.update(status='partial', point_count=len(points), first_at=first[0], last_at=last[0],
                  first_count=first[1], last_count=last[1], change_addresses=change if len(points) > 1 else None,
                  change_percent=str(Decimal(change) * 100 / first[1]) if first[1] and len(points) > 1 else None,
                  observed_span_days=(dates[-1] - dates[0]).total_seconds() / 86400,
                  gap_count=sum((b-a).total_seconds() > 86400 for a, b in zip(dates, dates[1:])))
    return result, details


def nonnegative(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    if len(str(value)) > 160:
        return None
    from .core import number
    parsed = number(value)
    if parsed is None:
        return None
    # Canonicalize zero so an extreme zero exponent cannot expand fixed-point output.
    return '0' if parsed == 0 else str(parsed)


def bounded_label(value):
    return value[:160] if isinstance(value, str) else None


def market_tickers(payload, coin_id):
    raw = payload.get('tickers')
    rows = []
    summary = {'status': 'unavailable', 'source_id': 'market_tickers', 'page': 1, 'page_size_bound': 100, 'complete': False,
               'usable_count': 0, 'ranked_markets': [],
               'usable_scope': 'data_quality_only_not_liquidity_assessed',
               'warning': 'Usable means data/identity/flag checks only, not an assessment of liquidity adequacy. High spreads and zero depth may still be usable data. Zero depth does not guarantee a sale. First-page sample, not all markets. Provider 2% orderbook depth is not a guaranteed quote or sale proceeds; no cross-venue executable total. Quote-side depth measures the other base asset, not this token sell pressure. Flags/trust are not wash-trading proof.'}
    details = {'received_count': len(raw) if isinstance(raw, list) else None, 'bound': 100,
               'truncated': isinstance(raw, list) and len(raw) > 100, 'rows': rows}
    if not isinstance(raw, list):
        return summary, details
    for index, value in enumerate(raw[:100]):
        row = mapping(value)
        reasons = []
        base, quote = row.get('coin_id') == coin_id, row.get('target_coin_id') == coin_id
        side = 'base' if base and not quote else 'quote' if quote and not base else 'unknown'
        if side == 'unknown':
            reasons.append('identity_conflict_or_missing')
        for flag in ('is_stale', 'is_anomaly'):
            if row.get(flag) is not False:
                reasons.append(flag + ('_true' if row.get(flag) is True else '_unknown_or_malformed'))
        market = mapping(row.get('market'))
        if type(market.get('has_trading_incentive')) is not bool:
            reasons.append('trading_incentive_unknown_or_malformed')
        if not all(isinstance(v, str) and v for v in (row.get('base'), row.get('target'), market.get('identifier'))):
            reasons.append('malformed_pair_or_venue')
        fields = {k: nonnegative(row.get(k)) for k in (
            'bid_ask_spread_percentage', 'cost_to_move_up_usd', 'cost_to_move_down_usd')}
        if any(v is None for v in fields.values()):
            reasons.append('missing_or_invalid_depth_or_spread')
        if any(timestamp(row.get(k)) is None for k in ('timestamp', 'last_traded_at', 'last_fetch_at')):
            reasons.append('invalid_or_future_timestamp')
        volume = nonnegative(mapping(row.get('converted_volume')).get('usd'))
        normalized = {'index': index, 'market': {
                          'identifier': bounded_label(market.get('identifier')), 'name': bounded_label(market.get('name')),
                          'has_trading_incentive': market.get('has_trading_incentive') if type(market.get('has_trading_incentive')) is bool else None},
                      'base': bounded_label(row.get('base')), 'target': bounded_label(row.get('target')),
                      'asset_side': side, 'volume_usd': volume, **fields,
                      'liquidity_adequacy': 'not_assessed',
                      'is_stale': row.get('is_stale') if type(row.get('is_stale')) is bool else None,
                      'is_anomaly': row.get('is_anomaly') if type(row.get('is_anomaly')) is bool else None,
                      'base_sell_2pct_usd': fields['cost_to_move_down_usd'] if side == 'base' else None,
                      'timestamp': row.get('timestamp'), 'trust_score': bounded_label(row.get('trust_score'))}
        rows.append({'raw': value, 'excluded_reasons': reasons, 'usable': not reasons,
                     'usable_scope': 'data_quality_only_not_liquidity_assessed', 'normalized': normalized})
    usable = [r['normalized'] for r in rows if r['usable']]
    usable.sort(key=lambda r: ((Decimal(r['volume_usd']) if r['volume_usd'] else Decimal(-1)).copy_negate(), r['index']))
    summary.update(status='partial' if usable else 'unavailable', usable_count=len(usable),
                   exclusion_reason_counts=dict(Counter(reason for r in rows for reason in r['excluded_reasons'])),
                   received_count=len(raw), excluded_count=sum(not r['usable'] for r in rows),
                   ranked_markets=usable[:5], reason='sampled_first_page' if usable else 'no_usable_depth_rows')
    return summary, details


def supply_diagnostics(breakdown, md, coin_id):
    fields = ('total_supply', 'circulating_supply', 'outstanding_supply', 'non_circulating_supply')
    supply = mapping(breakdown.get('supply_data'))
    valid_identity = bool(coin_id) and breakdown.get('id') == coin_id
    wallets = breakdown.get('non_circulating_wallets')
    rows = wallets if isinstance(wallets, list) else []
    anomalies = sum(mapping(row).get('anomaly') is True for row in rows)
    unknown = sum(type(mapping(row).get('anomaly')) is not bool for row in rows)
    values = {key: nonnegative(supply.get(key)) if valid_identity else None for key in fields}
    updated = supply.get('last_updated') if valid_identity and timestamp(supply.get('last_updated')) else None
    usable = valid_identity and any(value is not None for value in values.values())
    denominators = {k: nonnegative(md.get(k)) for k in ('total_supply', 'circulating_supply', 'max_supply')}
    quality = []
    if not updated:
        quality.append('missing_supply_timestamp')
    if not isinstance(wallets, list):
        quality.append('wallet_list_unavailable')
    if anomalies:
        quality.append('anomalous_wallet_updates')
    if unknown:
        quality.append('unknown_wallet_anomaly_flags')
    if values['total_supply'] is not None and values['circulating_supply'] is not None:
        if Decimal(values['circulating_supply']) > Decimal(values['total_supply']):
            quality.append('circulating_exceeds_total')
    differing = {key: {'breakdown': values[key], 'coin_market_data': denominators[key]}
                 for key in ('total_supply', 'circulating_supply')
                 if values[key] is not None and denominators[key] is not None
                 and Decimal(values[key]) != Decimal(denominators[key])}
    return {'status': 'partial' if usable else 'unavailable',
            'source_id': 'supply_breakdown' if usable else None,
            'data_quality': quality, 'unavailable_fields': [key for key, value in values.items() if value is None],
            'denominator_differences': differing,
            'scope': 'coingecko-coin-all-platforms:' + str(coin_id), **values,
            'supply_updated_at': updated, 'price_timestamp_is_supply_timestamp': False,
            'coin_market_data_denominators': denominators,
            'anomalous_wallet_count': anomalies if valid_identity else None,
            'unknown_anomaly_flag_count': unknown if valid_identity else None,
            'wallet_count': len(rows) if valid_identity and isinstance(wallets, list) else None,
            'reason': 'provider_supply_observation' if usable else 'missing_or_unverified_breakdown',
            'warning': 'Anomaly=true means unreliable balance update; provider circulating supply falls back to last known-good balance pending review. Missing anomaly flags are unknown, not clean. Global provider denominators differ from Solana mint supply. Balances/labels do not establish team ownership, staking, vesting or future unlocks.'}


def without_observation_times(value):
    if isinstance(value, dict):
        return {key: without_observation_times(item) for key, item in value.items()
                if key not in ('last_updated', 'last_updated_at', 'retrieved_at', 'last_fetch_at')}
    if isinstance(value, list):
        return [without_observation_times(item) for item in value]
    return value


def semantic_investor(snapshot):
    details = snapshot.get('investor_details', {})
    summary = snapshot.get('investor_evidence', {})
    markets = []
    for row in details.get('market_tickers', {}).get('rows', []):
        # Scope annotations explain the reader contract, not a new provider observation.
        item = {key: value for key, value in row['normalized'].items()
                if key not in ('timestamp', 'index', 'liquidity_adequacy')}
        markets.append({'value': item, 'usable': row['usable'], 'excluded_reasons': row['excluded_reasons']})
    return {'holders_points': details.get('holders_history', {}).get('points'),
            'holders_status': summary.get('holders_history', {}).get('status'),
            'markets': markets, 'market_status': summary.get('markets', {}).get('status'),
            'supply': {key: value for key, value in summary.get('supply_diagnostics', {}).items() if key != 'supply_updated_at'}}


def collect_investor(get, coverage, sources, mint, coin_id, breakdown, md):
    payload = get('holders_history', f'/onchain/networks/solana/tokens/{mint}/holders_chart', {'days': '30'})
    summary, details = holders_history(payload, mint, coin_id)
    coverage('holders_history', summary['status'] != 'unavailable', partial=True, reason=summary.get('reason') or 'observed_range_only')
    sources['holders_history']['upstream_at'] = summary.get('last_at')
    evidence, full = {'holders_history': summary}, {'holders_history': details}
    if coin_id:
        payload = get('market_tickers', f'/coins/{coin_id}/tickers', {'order': 'volume_desc', 'page': 1, 'depth': 'true'})
        markets, rows = market_tickers(payload, coin_id)
        coverage('market_tickers', bool(markets['usable_count']), partial=True, reason=markets.get('reason') or 'invalid_tickers')
        valid_times = [r['normalized']['timestamp'] for r in rows['rows'] if r['usable']]
        sources['market_tickers']['upstream_at'] = max(
            valid_times, key=lambda value: datetime.fromisoformat(value.replace('Z', '+00:00'))) if valid_times else None
        evidence['markets'], full['market_tickers'] = markets, rows
    else:
        evidence['markets'] = {'status': 'unavailable', 'reason': 'no_verified_coin_id', 'ranked_markets': []}
    full['supply_inputs'] = {'coin_id': coin_id,
        'coin_market_data_denominators': {k: md.get(k) for k in ('total_supply', 'circulating_supply', 'max_supply')},
        'breakdown_read_section': 'supply_breakdown'}
    evidence['supply_diagnostics'] = supply_diagnostics(breakdown, md, coin_id)
    if 'supply_breakdown' in sources:
        diagnostic = evidence['supply_diagnostics']
        if diagnostic['status'] == 'unavailable':
            sources['supply_breakdown']['status'] = 'unavailable'
        coverage('supply_breakdown', diagnostic['status'] != 'unavailable', partial=True, reason=diagnostic['reason'])
        sources['supply_breakdown']['upstream_at'] = diagnostic['supply_updated_at']
    evidence['future_unlocks'] = {
        'status': 'not_established', 'docs_reviewed_at': '2026-12-04',
        'official_reference': 'https://docs.coingecko.com/llms.txt',
        'reason': 'No documented future unlock calendar API verified in the official catalog reviewed on this date. This is a capability gap, not evidence of no unlocks or permanent API absence. Supply breakdown is not a vesting schedule.'}
    evidence['historical_supply'] = {
        'status': 'unavailable_on_current_plan', 'required_plan': 'Enterprise',
        'official_reference': 'https://docs.coingecko.com/reference/coins-id-circulating-supply-chart',
        'reason': 'Historical circulating supply requires Enterprise; not requested by default. Not a future unlock calendar.'}
    return evidence, full
