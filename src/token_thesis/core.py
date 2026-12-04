"""Pure, deterministic research calculations; absent values never become zero."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import operator
import re

BASE58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
OPS = {'>=': operator.ge, '<=': operator.le, '>': operator.gt, '<': operator.lt}
TIMESTAMP = re.compile(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?(Z|[+-]\d{2}:[0-5]\d)')


def now():
    return datetime.now(timezone.utc).isoformat()


def validate_mint(value):
    if not isinstance(value, str) or not re.fullmatch(r'[1-9A-HJ-NP-Za-km-z]{32,44}', value):
        raise ValueError('Expected a Solana mint, not a ticker or URL. Use resolve_token first.')
    n = 0
    for c in value:
        n = n * 58 + BASE58.index(c)
    raw_len = (n.bit_length() + 7) // 8 + len(value) - len(value.lstrip('1'))
    if raw_len != 32:
        raise ValueError('Solana mint must decode to exactly 32 bytes.')
    return value


def number(value):
    if value is None or isinstance(value, (bool, dict, list)):
        return None
    if isinstance(value, str) and len(value) > 256:
        return None
    try:
        d = Decimal(str(value))
        return d if d.is_finite() and d >= 0 and (d == 0 or -100 <= d.adjusted() <= 100) else None
    except (InvalidOperation, ValueError):
        return None


def numeric(value):
    n = number(value)
    return str(n) if n is not None else None


def validate_conditions(conditions):
    if not isinstance(conditions, list) or len(conditions) > 20:
        raise ValueError('Conditions must be a list of at most 20 rules.')
    validated = []
    for c in conditions:
        if (not isinstance(c, dict) or set(c) - {'metric', 'op', 'value'}
                or not isinstance(c.get('metric'), str) or not c['metric'].strip()
                or not isinstance(c.get('op'), str) or c['op'] not in OPS
                or isinstance(c.get('value'), float) or number(c.get('value')) is None):
            raise ValueError('Each condition needs metric, op (> >= < <=), and a finite nonnegative decimal string or integer; binary floats are refused.')
        validated.append({**c, 'value': str(c['value'])} if isinstance(c['value'], Decimal) else c)
    return validated


def timestamp(value):
    match = TIMESTAMP.fullmatch(value) if isinstance(value, str) else None
    if match:
        whole, fraction, zone = match.groups()
        try:
            return datetime.fromisoformat(whole + zone), Decimal(fraction or '0')
        except ValueError:
            pass
    return None


def observation_cutoff(snapshot, observation=None):
    """Use the observation's retrieval, never a later offline revision's creation."""
    observation = observation or {}
    source = next((s for s in snapshot.get('sources', [])
                   if s.get('id') == observation.get('source')), {})
    return (observation.get('retrieved_at') or source.get('retrieved_at')
            or snapshot.get('market_observed_at') or snapshot.get('created_at') or now())


def observation_freshness(current_at, previous_at=None, *, has_baseline=False,
                          current_cutoff=None, previous_cutoff=None):
    values = (previous_at, current_at) if has_baseline else (current_at,)
    parsed = [timestamp(value) for value in values]
    if any(value not in (None, '') and time is None for value, time in zip(values, parsed)):
        return 'invalid_timestamp'
    cutoffs = (previous_cutoff, current_cutoff) if has_baseline else (current_cutoff,)
    for observed, cutoff in zip(parsed, cutoffs):
        limit = timestamp(cutoff if cutoff is not None else now())
        if limit is None or (observed is not None and observed > limit):
            return 'invalid_timestamp'
    if any(time is None for time in parsed):
        return 'missing_timestamp'
    if not has_baseline:
        return 'no_baseline'
    before, after = parsed
    if after > before:
        return 'advanced'
    return 'repeated' if after == before else 'regressed'


def same_measurement(old, new):
    return bool(old.get('unit') and old.get('scope') and all(
        old.get(key) == new.get(key) for key in ('scope', 'unit', 'source')
    ))


def metric_freshness(current, previous=None, *, current_cutoff=None, previous_cutoff=None):
    if previous is not None and not same_measurement(previous, current):
        return 'not_comparable'
    if number(current.get('value')) is None or (
        previous is not None and number(previous.get('value')) is None
    ):
        return 'unavailable'
    return observation_freshness(current.get('upstream_at'), (previous or {}).get('upstream_at'),
                                 has_baseline=previous is not None,
                                 current_cutoff=current.get('retrieved_at') or current_cutoff,
                                 previous_cutoff=(previous or {}).get('retrieved_at') or previous_cutoff)


def evaluate_conditions(snapshot, conditions, baseline=None):
    out = []
    for c in validate_conditions(conditions):
        m = snapshot.get('metrics', {}).get(c['metric'], {})
        v = number(m.get('value'))
        threshold = number(c['value'])
        assert threshold is not None  # validate_conditions has already checked this.
        status = 'unknown' if v is None else ('passed' if OPS[c['op']](v, threshold) else 'failed')
        previous = baseline.get('metrics', {}).get(c['metric'], {}) if baseline is not None else None
        out.append({**c, 'status': status, 'observed': numeric(v), 'scope': m.get('scope'), 'unit': m.get('unit'),
                    'upstream_at': m.get('upstream_at'), 'observation_freshness': metric_freshness(
                        m, previous, current_cutoff=observation_cutoff(snapshot, m),
                        previous_cutoff=observation_cutoff(baseline, previous) if baseline is not None else None)})
    return out


def compare_conditions(old, new):
    conditions = new.get('conditions', [])
    previous = evaluate_conditions(old, conditions)
    current = evaluate_conditions(new, conditions, baseline=old)
    transitions = []
    for a, b in zip(previous, current):
        freshness = b['observation_freshness']
        transitions.append({**b, 'comparison_status': freshness if freshness in ('not_comparable', 'unavailable') else 'comparable',
                            'previous_status': a['status'], 'previous_observed': a['observed'],
                            'previous_scope': a['scope'], 'previous_unit': a['unit'], 'previous_upstream_at': a['upstream_at']})
    return current, transitions


def compare(old, new):
    if old['mint'] != new['mint'] or old['network'] != new['network']:
        raise ValueError('Cannot compare different token identities.')
    changes = {}
    for key in sorted(set(old['metrics']) | set(new['metrics'])):
        a, b = old['metrics'].get(key, {}), new['metrics'].get(key, {})
        av, bv = number(a.get('value')), number(b.get('value'))
        freshness = metric_freshness(b, a, current_cutoff=observation_cutoff(new, b),
                                     previous_cutoff=observation_cutoff(old, a))
        if freshness == 'not_comparable':
            changes[key] = {'status': 'not_comparable', 'old': a, 'new': b}
        elif av is None or bv is None:
            changes[key] = {'status': 'unavailable', 'old': a.get('value'), 'new': b.get('value')}
        else:
            with localcontext() as ctx:
                ctx.prec = 50
                diff = bv - av
                pct = str(diff / av * 100) if av else None
            changes[key] = {'status': 'changed' if diff else 'unchanged', 'old': str(av), 'new': str(bv),
                            'absolute': str(diff), 'percent': pct, 'scope': b.get('scope'), 'unit': b.get('unit'),
                            'upstream_timestamp_unchanged': freshness == 'repeated',
                            'upstream_timestamp_unavailable': freshness in ('missing_timestamp', 'invalid_timestamp')}
        changes[key]['observation_freshness'] = freshness
        changes[key]['previous_upstream_at'] = a.get('upstream_at')
        changes[key]['upstream_at'] = b.get('upstream_at')
    a_pools = {x['address'] for x in old.get('pools', [])}
    b_pools = {x['address'] for x in new.get('pools', [])}
    return {'baseline_id': old.get('id'), 'current_id': new.get('id'), 'metrics': changes,
            'pool_set_changed': a_pools != b_pools, 'pools_added': sorted(b_pools - a_pools),
            'pools_removed': sorted(a_pools - b_pools),
            'primary_pool_changed': (old.get('pools') or [{}])[0].get('address') != (new.get('pools') or [{}])[0].get('address'),
            'caution': 'Sampled pool set changes are not proof of trading migration. Repeated API/cache data is not independent market confirmation.'}
