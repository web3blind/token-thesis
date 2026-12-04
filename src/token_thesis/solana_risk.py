"""Read-only mint controls and explicitly caller-attributed holder samples.

Layout reference: solana-program/token-2022 commit
82b27f08934328081b742da93fc132b0372a3465, interface/src/{state,extension/mod}.rs.
No score, ownership inference, program-upgrade analysis, or holder discovery.
"""
import base64
import binascii
from copy import deepcopy
from decimal import Decimal, localcontext
from hashlib import sha256
import json
import os
import struct
import subprocess
import sys
import time

from .core import BASE58, now, timestamp, validate_mint

LEGACY = 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA'
TOKEN_2022 = 'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb'
MAINNET = '5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d'
ENDPOINTS = ('https://api.mainnet-beta.solana.com', 'https://solana-rpc.publicnode.com')
MAX_ACCOUNT = 65536
MAX_RESPONSE = 100000
CONTROL_NAMES = ('permanent_delegate', 'transfer_fee_config', 'transfer_hook', 'default_account_state', 'non_transferable')
LIMITATIONS = ['Program upgrade/controller powers and authority key custody are unassessed.',
               'Token-account delegates, balances and individual frozen accounts are not inspected.',
               'Unknown/unassessed extensions may impose additional controls.']


class InvalidMint(ValueError):
    """Malformed, unsupported, or non-mint account evidence."""


def _address(raw, *, nullable=False):
    if nullable and not any(raw):
        return None
    n = int.from_bytes(raw, 'big')
    text = ''
    while n:
        n, rem = divmod(n, 58)
        text = BASE58[rem] + text
    return '1' * (len(raw) - len(raw.lstrip(b'\0'))) + text


def _coption(raw):
    tag = int.from_bytes(raw[:4], 'little')
    if tag not in (0, 1):
        raise InvalidMint('invalid_authority_option')
    # COption None ignores the following bytes; do not interpret stale payload.
    return _address(raw[4:]) if tag else None


def _extensions(raw):
    if len(raw) == 82:
        return {}
    if len(raw) < 166 or len(raw) == 355 or any(raw[82:165]) or raw[165] != 1:
        raise InvalidMint('invalid_mint_extension_layout')
    out = {}
    pos = 166
    while pos < len(raw):
        tail = raw[pos:]
        if not any(tail):
            break
        if len(tail) < 4:
            raise InvalidMint('truncated_tlv_header')
        typ, size = struct.unpack_from('<HH', raw, pos)
        if typ == 0 or typ in out or len(out) >= 128:
            raise InvalidMint('duplicate_or_invalid_extension')
        pos += 4
        if pos + size > len(raw):
            raise InvalidMint('truncated_tlv_value')
        if typ in {2, 5, 7, 8, 11, 13, 15, 17, 27}:
            raise InvalidMint('token_account_extension_on_mint')
        out[typ] = raw[pos:pos + size]
        pos += size
    return out


def _fee(raw):
    epoch, maximum, bps = struct.unpack('<QQH', raw)
    if bps > 10000:
        raise InvalidMint('invalid_transfer_fee')
    return {'epoch': str(epoch), 'maximum_fee_raw': str(maximum), 'basis_points': bps}


def _controls(ext):
    result: dict[str, object] = {name: {'status': 'absent'} for name in CONTROL_NAMES}
    specs = {1: ('transfer_fee_config', 108), 6: ('default_account_state', 1),
             9: ('non_transferable', 0), 12: ('permanent_delegate', 32), 14: ('transfer_hook', 64)}
    for typ, (name, size) in specs.items():
        if typ not in ext:
            continue
        value = ext[typ]
        if len(value) != size:
            raise InvalidMint('invalid_extension_length')
        item: dict[str, object] = {'status': 'present'}
        if typ == 12:
            authority = _address(value, nullable=True)
            item.update(status='active' if authority else 'disabled', authority=authority,
                        capabilities=['transfer_holder_tokens', 'burn_holder_tokens'] if authority else [],
                        holder_can_revoke=False)
        elif typ == 14:
            item.update(authority=_address(value[:32], nullable=True), program_id=_address(value[32:], nullable=True))
            item['status'] = 'active' if item['program_id'] else 'disabled'
            item['can_update_program'] = item['authority'] is not None
        elif typ == 1:
            item.update(config_authority=_address(value[:32], nullable=True),
                        withdraw_authority=_address(value[32:64], nullable=True),
                        withheld_amount_raw=str(int.from_bytes(value[64:72], 'little')),
                        older_fee=_fee(value[72:90]), newer_fee=_fee(value[90:108]),
                        effective_fee_status='unassessed_without_current_epoch')
        elif typ == 6:
            if value[0] not in (1, 2):
                raise InvalidMint('invalid_default_account_state')
            item.update(state='frozen' if value[0] == 2 else 'initialized')
        result[name] = item
    result['unassessed_extensions'] = [{'type': t, 'length': len(v), 'sha256': sha256(v).hexdigest()}
                                          for t, v in ext.items() if t not in specs]
    return result


def parse_mint_account(mint, account):
    """Pure raw getAccountInfo value parser; invalid evidence raises InvalidMint.

    This proves layout/owner only, not chain identity; probe_mint_controls adds it.
    Both legacy and Token-2022 base-only mints establish extension absence.
    """
    validate_mint(mint)
    if not isinstance(account, dict) or account.get('owner') not in (LEGACY, TOKEN_2022):
        raise InvalidMint('unknown_owner_or_missing_account')
    if account.get('executable') is not False:
        raise InvalidMint('invalid_executable_flag')
    data = account.get('data')
    if not isinstance(data, list) or len(data) != 2 or data[1] != 'base64' or not isinstance(data[0], str):
        raise InvalidMint('raw_base64_required')
    if len(data[0]) > ((MAX_ACCOUNT + 2) // 3) * 4:
        raise InvalidMint('account_size_limit')
    try:
        raw = base64.b64decode(data[0], validate=True)
    except (ValueError, binascii.Error):
        raise InvalidMint('invalid_base64') from None
    if not 82 <= len(raw) <= MAX_ACCOUNT or raw[45] != 1:
        raise InvalidMint('uninitialized_or_invalid_mint')
    if 'space' in account and (type(account['space']) is not int or account['space'] != len(raw)):
        raise InvalidMint('account_space_mismatch')
    if account['owner'] == LEGACY and len(raw) != 82:
        raise InvalidMint('legacy_mint_size')
    ext = _extensions(raw)
    supply = int.from_bytes(raw[36:44], 'little')
    with localcontext() as ctx:
        ctx.prec = 300
        ui_supply = format(Decimal(supply).scaleb(-raw[44]), 'f')
    return {'status': 'ok', 'mint': mint, 'program': account['owner'], 'supply_raw': str(supply),
            'decimals': raw[44], 'supply_tokens': ui_supply,
            'controls': {'mint_authority': _coption(raw[:36]), 'freeze_authority': _coption(raw[46:82]), **_controls(ext)},
            'provenance': {'layout_reference': 'https://github.com/solana-program/token-2022/blob/82b27f08934328081b742da93fc132b0372a3465/interface/src/extension/mod.rs',
                           'account_bytes': len(raw), 'account_sha256': sha256(raw).hexdigest(),
                           'encoding': 'base64', 'extension_evidence': 'legacy_layout' if account['owner'] == LEGACY else 'complete_raw_tlv'},
            'limitations': list(LIMITATIONS)}


def _unavailable(mint, reason, attempts=None):
    return {'status': 'unavailable', 'mint': mint, 'reason': reason,
            'controls': {k: {'status': 'unavailable'} for k in ('mint_authority', 'freeze_authority', *CONTROL_NAMES)},
            'provenance': {'retrieved_at': now(), 'attempts': attempts or []}, 'limitations': list(LIMITATIONS)}


def _rpc(endpoint, method, params, remaining):
    from .web import safe_target, PinnedHTTPS
    host, ip, path = safe_target(endpoint)
    conn = PinnedHTTPS(host, ip)
    conn.timeout = max(0.1, min(6, remaining))
    try:
        conn.request('POST', path, body=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}),
                     headers={'Content-Type': 'application/json', 'Accept-Encoding': 'identity'})
        response = conn.getresponse()
        if response.status != 200:
            raise InvalidMint('rpc_http_' + str(response.status))
        if response.getheader('Content-Encoding', 'identity') not in ('identity', ''):
            raise InvalidMint('rpc_compressed_response')
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise InvalidMint('rpc_response_limit')
        return json.loads(raw)
    finally:
        conn.close()


def _result(response):
    if not isinstance(response, dict) or response.get('jsonrpc') != '2.0' or type(response.get('id')) is not int or response['id'] != 1:
        raise InvalidMint('rpc_invalid_envelope')
    if 'error' in response or 'result' not in response:
        raise InvalidMint('rpc_error')
    return response['result']


def _probe(mint, transport, budget):
    deadline = time.monotonic() + budget
    attempts = []
    for endpoint in ENDPOINTS:
        try:
            if time.monotonic() >= deadline:
                raise InvalidMint('total_timeout')
            genesis = _result(transport(endpoint, 'getGenesisHash', [], deadline - time.monotonic()))
            if genesis != MAINNET:
                raise InvalidMint('chain_mismatch')
            if time.monotonic() >= deadline:
                raise InvalidMint('total_timeout')
            result = _result(transport(endpoint, 'getAccountInfo', [mint, {'encoding': 'base64', 'commitment': 'finalized'}], deadline - time.monotonic()))
            if time.monotonic() >= deadline:
                raise InvalidMint('total_timeout')
            if not isinstance(result, dict) or not isinstance(result.get('context'), dict):
                raise InvalidMint('rpc_missing_context')
            slot = result['context'].get('slot')
            if type(slot) is not int or slot < 0:
                raise InvalidMint('rpc_invalid_slot')
            parsed = parse_mint_account(mint, result.get('value'))
            parsed['provenance'].update(rpc=endpoint, genesis_hash=genesis, slot=slot,
                                        commitment='finalized', retrieved_at=now(), attempts=attempts,
                                        context=result['context'])
            return parsed
        except Exception as exc:
            reason = str(exc) if isinstance(exc, InvalidMint) else 'rpc_transport_or_decode_failure'
            attempts.append({'rpc': endpoint, 'reason': reason})
    return _unavailable(mint, 'all_public_rpc_failed', attempts)


def probe_mint_controls(mint, *, transport=None, timeout=25):
    """Bounded mainnet-only probe. Injected transport(endpoint,method,params,remaining)
    returns a JSON-RPC envelope and must obey its remaining deadline (tests only).
    Default network runs in a secret-free subprocess, including DNS, under one deadline.
    """
    validate_mint(mint)
    if type(timeout) not in (int, float) or not 0 < timeout <= 30:
        raise ValueError('timeout must be in (0,30]')
    if transport is not None:
        return _probe(mint, transport, timeout)
    env = {k: v for k, v in os.environ.items() if k in {
        'PATH', 'PYTHONPATH', 'LANG', 'LC_ALL', 'PYTHONIOENCODING', 'TMPDIR', 'SYSTEMROOT'}}
    env['PYTHONPATH'] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        run = subprocess.run([sys.executable, '-m', 'token_thesis.solana_risk'],
                             input=json.dumps({'mint': mint, 'timeout': timeout}), text=True,
                             capture_output=True, timeout=timeout, env=env)
        if run.returncode or len(run.stdout) > 200000:
            return _unavailable(mint, 'rpc_worker_failure')
        result = json.loads(run.stdout)
        if not isinstance(result, dict) or result.get('mint') != mint or result.get('status') not in ('ok', 'unavailable'):
            return _unavailable(mint, 'rpc_worker_invalid_result')
        return result
    except subprocess.TimeoutExpired:
        return _unavailable(mint, 'total_timeout')
    except (OSError, ValueError):
        return _unavailable(mint, 'rpc_worker_failure')


def _units(value):
    if type(value) is int and 0 <= value <= 2**64 - 1:
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 20:
        return _units(int(value))
    raise ValueError('Expected unsigned u64 raw token units, not floats or UI balances.')


def summarize_holder_concentration(rows, total_supply, attributions=None, *, decimals=0, observed_at=None, mint=None):
    """Rows: [{address: unique normalized holder identity, balance_raw: u64}].

    Caller must aggregate token accounts to holders BEFORE calling; no identity inference.
    attributions: {address: {category, evidence:[{source, observed_at, claim,
    subject, mint}], confirmed: bool}}. Only category='staking', confirmed=True,
    nonempty structured evidence matching subject is exclusion-eligible. This is
    caller-attested evidence, NOT truth verification by this function. Parent must
    verify sources/claim/mint and ensure balances/supply share snapshot and mint.
    Source references remain caller attestations: supplying a URL alone never
    establishes on-chain classification. Pass mint explicitly to permit exclusions.
    All percentages use TOTAL mint supply, never filtered sample supply (80-digit
    decimal precision for repeating ratios; the integer denominator is preserved).
    """
    if mint is not None:
        validate_mint(mint)
    supply = _units(total_supply)
    if not supply or type(decimals) is not int or not 0 <= decimals <= 255:
        raise ValueError('Positive supply and valid decimals required.')
    if timestamp(observed_at) is None:
        raise ValueError('Explicit timezone-aware observation timestamp required.')
    if not isinstance(rows, list) or len(rows) > 10000 or (attributions is not None and not isinstance(attributions, dict)):
        raise ValueError('Invalid bounded holder sample.')
    attrs = attributions or {}
    seen, included, excluded, unknown = set(), [], [], []
    categories = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Invalid holder row.')
        address = validate_mint(row.get('address'))
        if address in seen:
            raise ValueError('Duplicate holder identity.')
        seen.add(address)
        balance = _units(row.get('balance_raw'))
        attr = attrs.get(address, {})
        if not isinstance(attr, dict):
            raise ValueError('Invalid attribution.')
        evidence = attr.get('evidence', [])
        backed = (isinstance(evidence, list) and bool(evidence) and all(
            isinstance(e, dict) and mint is not None and e.get('mint') == mint
            and e.get('subject') == address and timestamp(e.get('observed_at')) is not None
            and all(isinstance(e.get(k), str) and bool(e[k].strip()) for k in ('source', 'claim', 'mint'))
            for e in evidence))
        category = attr.get('category', 'unknown')
        if not isinstance(category, str) or not category or len(category) > 100:
            raise ValueError('Invalid category.')
        effective = category if backed and attr.get('confirmed') is True else 'unknown'
        categories[effective] = categories.get(effective, 0) + balance
        if effective == 'staking':
            excluded.append(balance)
        else:
            included.append(balance)
        if effective == 'unknown':
            unknown.append(address)
    total = sum(included) + sum(excluded)
    if total > supply:
        raise ValueError('Sample exceeds mint supply; units/aggregation/snapshot invalid.')
    with localcontext() as ctx:
        ctx.prec = 80
        def share(n):
            return format(Decimal(n) * 100 / Decimal(supply), 'f')
        metrics = {'sample_percent_total_supply': share(total), 'excluded_staking_percent_total_supply': share(sum(excluded)),
                   'observed_nonstaking_subset_percent_total_supply': share(sum(included)),
                   'observed_nonstaking_top1_percent_total_supply': share(sum(sorted(included, reverse=True)[:1])),
                   'observed_nonstaking_top5_percent_total_supply': share(sum(sorted(included, reverse=True)[:5])),
                   'raw_sample_top1_percent_total_supply': share(max(included + excluded, default=0)),
                   'raw_sample_top5_percent_total_supply': share(sum(sorted(included + excluded, reverse=True)[:5]))}
    return {'status': 'sample_only', 'mint': mint, 'total_supply_raw': str(supply), 'unit': 'raw_token_units', 'decimals': decimals,
            'observed_at': observed_at, 'rows': deepcopy(rows), 'attributions': deepcopy(attrs),
            'sample_balance_raw': str(total), 'excluded_staking_raw': str(sum(excluded)),
            'sample_count': len(rows), 'excluded_staking_count': len(excluded), 'unknown_attribution_addresses': unknown,
            'category_balances_raw': {k: str(v) for k, v in categories.items()}, 'metrics': metrics,
            'limitations': ['Incomplete holder universe; filtered top-N is not the true nonstaking top-N.',
                            'Staking exclusions are caller-attested, source truth is not verified here.',
                            'No staking exclusion without explicit confirmed structured evidence.',
                            'Caller must ensure same mint, snapshot and normalized holder aggregation.']}


if __name__ == '__main__':
    try:
        request = json.loads(sys.stdin.read(1000))
        validate_mint(request['mint'])
        output = _probe(request['mint'], _rpc, min(30, max(0.1, float(request['timeout']))))
    except Exception:
        output = {'status': 'unavailable', 'reason': 'rpc_worker_failure'}
    print(json.dumps(output))
