"""Pure, deterministic research calculations; absent values never become zero."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import operator
import re

BASE58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
OPS = {'>=': operator.ge, '<=': operator.le, '>': operator.gt, '<': operator.lt}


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
    try:
        d = Decimal(str(value))
        return d if d.is_finite() and d >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def numeric(value):
    n = number(value)
    return str(n) if n is not None else None


def validate_conditions(conditions):
    if not isinstance(conditions, list) or len(conditions) > 20:
        raise ValueError('Conditions must be a list of at most 20 rules.')
    for c in conditions:
        if (not isinstance(c, dict) or set(c) - {'metric', 'op', 'value'}
                or not isinstance(c.get('metric'), str) or c.get('op') not in OPS
                or number(c.get('value')) is None):
            raise ValueError('Each condition needs metric, op (> >= < <=), and a finite nonnegative value.')
    return conditions


def evaluate_conditions(snapshot, conditions):
    out = []
    for c in validate_conditions(conditions):
        m = snapshot.get('metrics', {}).get(c['metric'], {})
        v = number(m.get('value'))
        threshold = number(c['value'])
        assert threshold is not None  # validate_conditions has already checked this.
        status = 'unknown' if v is None else ('passed' if OPS[c['op']](v, threshold) else 'failed')
        out.append({**c, 'status': status, 'observed': numeric(v), 'scope': m.get('scope'), 'unit': m.get('unit')})
    return out


def compare(old, new):
    if old['mint'] != new['mint'] or old['network'] != new['network']:
        raise ValueError('Cannot compare different token identities.')
    changes = {}
    for key in sorted(set(old['metrics']) | set(new['metrics'])):
        a, b = old['metrics'].get(key, {}), new['metrics'].get(key, {})
        av, bv = number(a.get('value')), number(b.get('value'))
        if not a or not b or a.get('scope') != b.get('scope') or a.get('unit') != b.get('unit'):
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
                            'upstream_timestamp_unchanged': bool(a.get('upstream_at') and a.get('upstream_at') == b.get('upstream_at')),
                            'upstream_timestamp_unavailable': not a.get('upstream_at') or not b.get('upstream_at')}
    a_pools = {x['address'] for x in old.get('pools', [])}
    b_pools = {x['address'] for x in new.get('pools', [])}
    return {'baseline_id': old.get('id'), 'current_id': new.get('id'), 'metrics': changes,
            'pool_set_changed': a_pools != b_pools, 'pools_added': sorted(b_pools - a_pools),
            'pools_removed': sorted(a_pools - b_pools),
            'primary_pool_changed': (old.get('pools') or [{}])[0].get('address') != (new.get('pools') or [{}])[0].get('address'),
            'caution': 'Sampled pool set changes are not proof of trading migration. Repeated API/cache data is not independent market confirmation.'}
