import base64
import json
import struct
import subprocess

import pytest
from token_thesis import solana_risk as s

MINT = 'pumpCmXqMfrsAkQ5r49WcJnRayYRqmXz6ae8H7H9Dfn'
AT = '2026-12-03T00:00:00Z'
A = s._address(bytes([1]) * 32)
B = s._address(bytes([2]) * 32)
C = s._address(bytes([3]) * 32)


def raw():
    return b'\0' * 36 + struct.pack('<QBB', 18446744073709551615, 9, 1) + b'\0' * 36


def tlv(t, v):
    return struct.pack('<HH', t, len(v)) + v


def account(data=None, owner=s.LEGACY):
    data = raw() if data is None else data
    return {'owner': owner, 'executable': False, 'space': len(data), 'data': [base64.b64encode(data).decode(), 'base64']}


def extended(*entries):
    return raw() + bytes(83) + b'\1' + b''.join(entries)


def parse(data, owner=s.TOKEN_2022):
    return s.parse_mint_account(MINT, account(data, owner))


def test_legacy():
    result = parse(raw(), s.LEGACY)
    assert result['controls']['permanent_delegate']['status'] == 'absent'
    assert result['controls']['freeze_authority'] is None
    assert result['supply_tokens'] == '18446744073.709551615'
    assert result['provenance']['extension_evidence'] == 'legacy_layout'


@pytest.mark.parametrize('value,status', [(bytes([1])*32, 'active'), (bytes(32), 'disabled')])
def test_delegate(value, status):
    result = parse(extended(tlv(12, value)))['controls']['permanent_delegate']
    assert result['status'] == status
    assert result['authority'] == (A if status == 'active' else None)
    assert result['holder_can_revoke'] is False
    assert bool(result['capabilities']) == (status == 'active')


@pytest.mark.parametrize('data', [raw(), extended(), extended(bytes(10))])
def test_token2022_verified_absence(data):
    assert parse(data)['controls']['permanent_delegate']['status'] == 'absent'


def test_authorities_and_none_payload():
    data = struct.pack('<I', 1) + bytes(32) + raw()[36:46] + struct.pack('<I', 0) + bytes([7])*32
    controls = parse(data)['controls']
    assert controls['mint_authority'] == '1'*32
    assert controls['freeze_authority'] is None


@pytest.mark.parametrize('data', [
    b'', raw()[:45] + b'\0' + raw()[46:], bytes([2])+raw()[1:],
    raw() + bytes(83), raw() + bytes(83) + b'\2',
    raw() + b'\1' + bytes(82) + b'\1',
    extended(tlv(12, bytes(32)), tlv(12, bytes(32))),
    extended(struct.pack('<HH', 12, 32) + bytes(31)),
    extended(tlv(12, bytes(31))), extended(b'\1'),
    extended(bytes(4) + tlv(12, bytes(32))),
    extended(tlv(2, bytes(8))), extended(tlv(6, b'\0')),
    extended(tlv(1, bytes(107))), bytes(355),
])
def test_invalid_fail_closed(data):
    with pytest.raises(s.InvalidMint):
        parse(data)


def test_unknown_extensions_not_safe():
    result = parse(extended(tlv(60000, b'abc'), tlv(12, bytes([1])*32)))
    assert result['controls']['unassessed_extensions'][0]['type'] == 60000
    assert result['controls']['permanent_delegate']['status'] == 'active'


def test_controls_unordered():
    fee = bytes([1])*32 + bytes(32) + struct.pack('<Q', 5) + struct.pack('<QQH', 1, 100, 25) + struct.pack('<QQH', 2, 200, 30)
    result = parse(extended(tlv(14, bytes([2])*32 + bytes([3])*32), tlv(9, b''), tlv(6, b'\2'), tlv(1, fee), bytes(2)))['controls']
    assert result['transfer_hook']['program_id'] == C
    assert result['transfer_hook']['authority'] == B
    assert result['non_transferable']['status'] == 'present'
    assert result['default_account_state']['state'] == 'frozen'
    assert result['transfer_fee_config']['older_fee'] == {'epoch': '1', 'maximum_fee_raw': '100', 'basis_points': 25}


@pytest.mark.parametrize('patch', [{'owner': A}, {'executable': True}, {'data': {'parsed': {'info': {}}}}, {'data': ['?', 'base64']}, {'space': 81}])
def test_account_evidence_invalid(patch):
    with pytest.raises(s.InvalidMint):
        s.parse_mint_account(MINT, {**account(), **patch})


def envelope(result):
    return {'jsonrpc': '2.0', 'id': 1, 'result': result}


def transport(endpoint, method, params, remaining):
    assert endpoint in s.ENDPOINTS and remaining > 0
    if method == 'getGenesisHash':
        return envelope(s.MAINNET)
    assert method == 'getAccountInfo'
    assert params == [MINT, {'encoding': 'base64', 'commitment': 'finalized'}]
    return envelope({'context': {'slot': 123}, 'value': account()})


def test_probe_provenance():
    assert s.validate_mint(s.MAINNET) == '5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d'
    result = s.probe_mint_controls(MINT, transport=transport)
    assert result['status'] == 'ok'
    assert result['provenance']['genesis_hash'] == s.MAINNET
    assert result['provenance']['slot'] == 123
    assert result['provenance']['commitment'] == 'finalized'


@pytest.mark.parametrize('mode', ['chain', 'error', 'secret', 'slot', 'missing', 'parsed'])
def test_probe_failclosed(mode):
    def fake(endpoint, method, params, remaining):
        if mode == 'secret':
            raise RuntimeError('private-api-key-do-not-leak')
        if mode == 'error':
            return {'jsonrpc': '2.0', 'id': 1, 'error': {'message': 'private-api-key-do-not-leak'}}
        if method == 'getGenesisHash':
            return envelope('wrong' if mode == 'chain' else s.MAINNET)
        context = {} if mode == 'missing' else {'slot': True if mode == 'slot' else 1}
        value = account()
        if mode == 'parsed':
            value['data'] = {'parsed': {'info': {}}}
        return envelope({'context': context, 'value': value})
    result = s.probe_mint_controls(MINT, transport=fake)
    assert result['status'] == 'unavailable'
    assert result['controls']['permanent_delegate']['status'] == 'unavailable'
    assert 'private-api-key' not in json.dumps(result)


def test_worker_timeout_secret_environment(monkeypatch):
    monkeypatch.setenv('COINGECKO_API_KEY', 'do-not-leak')
    def run(*args, **kwargs):
        assert 'COINGECKO_API_KEY' not in kwargs['env']
        assert kwargs['timeout'] == 25
        raise subprocess.TimeoutExpired(args[0], 25)
    monkeypatch.setattr(s.subprocess, 'run', run)
    assert s.probe_mint_controls(MINT)['reason'] == 'total_timeout'


def holders():
    return [{'address': A, 'balance_raw': '600'}, {'address': B, 'balance_raw': '200'}, {'address': C, 'balance_raw': '50'}]


def attribution(address, category='staking'):
    return {'category': category, 'confirmed': True, 'evidence': [{'source': 'https://example.org/staking-spec', 'observed_at': AT, 'claim': 'caller reviewed staking vault attribution', 'subject': address, 'mint': MINT}]}


def summary(rows=None, attrs=None, **kwargs):
    return s.summarize_holder_concentration(holders() if rows is None else rows, 1000, attrs, observed_at=AT, mint=MINT, **kwargs)


def test_holder_denominator_and_exclusions():
    rows = holders()
    result = summary(attrs={A: attribution(A), B: attribution(B, 'exchange')})
    assert result['excluded_staking_raw'] == '600'
    assert result['metrics']['observed_nonstaking_top1_percent_total_supply'] == '20'
    assert result['metrics']['observed_nonstaking_top5_percent_total_supply'] == '25'
    assert result['metrics']['raw_sample_top1_percent_total_supply'] == '60'
    assert result['metrics']['sample_percent_total_supply'] == '85'
    assert result['unknown_attribution_addresses'] == [C]
    assert result['status'] == 'sample_only' and result['rows'] == rows
    result['rows'][0]['balance_raw'] = '0'
    assert rows[0]['balance_raw'] == '600'


@pytest.mark.parametrize('mode', ['no_evidence', 'unconfirmed', 'wrong_subject', 'wrong_mint', 'url_only', 'unknown', 'custodian', 'lp', 'vesting'])
def test_no_invented_staking_exclusion(mode):
    a = attribution(A)
    if mode == 'no_evidence': a['evidence'] = []
    elif mode == 'unconfirmed': a['confirmed'] = False
    elif mode == 'wrong_subject': a['evidence'][0]['subject'] = B
    elif mode == 'wrong_mint': a['evidence'][0]['mint'] = B
    elif mode == 'url_only': a['evidence'] = ['https://example.org']
    else: a['category'] = mode
    assert summary(attrs={A: a})['excluded_staking_raw'] == '0'


@pytest.mark.parametrize('value', [1.0, 'NaN', 'Infinity', '-1', '1.1', True, 2**64])
def test_holder_invalid_units(value):
    with pytest.raises(ValueError):
        summary([{'address': A, 'balance_raw': value}])


def test_duplicates_and_overflow():
    with pytest.raises(ValueError): summary(holders() + [holders()[0]])
    with pytest.raises(ValueError): summary([{'address': A, 'balance_raw': 1001}])
    assert summary([])['sample_count'] == 0


def test_missing_mint_disables_exclusion():
    result = s.summarize_holder_concentration(holders(), 1000, {A: attribution(A)}, observed_at=AT)
    assert result['excluded_staking_raw'] == '0'


@pytest.mark.parametrize('status,body,encoding,reason', [
    (302, b'', 'identity', 'rpc_http_302'),
    (200, b'x' * (s.MAX_RESPONSE + 1), 'identity', 'rpc_response_limit'),
    (200, b'{}', 'gzip', 'rpc_compressed_response'),
])
def test_rpc_transport_limits(monkeypatch, status, body, encoding, reason):
    from token_thesis import web
    events = []
    class Response:
        def __init__(self): self.status = status
        def getheader(self, name, default): return encoding
        def read(self, size):
            assert size == s.MAX_RESPONSE + 1
            return body
    class Connection:
        def __init__(self, host, ip):
            assert (host, ip) == ('public.example', '8.8.8.8')
        def request(self, method, path, body, headers):
            assert method == 'POST'
            assert json.loads(body)['method'] == 'getGenesisHash'
            assert not any('key' in k.lower() for k in headers)
            events.append('request')
        def getresponse(self): return Response()
        def close(self): events.append('closed')
    monkeypatch.setattr(web, 'safe_target', lambda url: ('public.example', '8.8.8.8', '/'))
    monkeypatch.setattr(web, 'PinnedHTTPS', Connection)
    with pytest.raises(s.InvalidMint, match=reason):
        s._rpc(s.ENDPOINTS[0], 'getGenesisHash', [], 1)
    assert events == ['request', 'closed']


def test_total_deadline_after_transport(monkeypatch):
    clock = [0]
    monkeypatch.setattr(s.time, 'monotonic', lambda: clock[0])
    def slow(*args):
        clock[0] += 30
        return envelope(s.MAINNET)
    result = s.probe_mint_controls(MINT, transport=slow)
    assert result['status'] == 'unavailable'
    assert all(a['reason'] == 'total_timeout' for a in result['provenance']['attempts'])


def test_base64_bound_and_bad_fee():
    a = account()
    a['data'][0] = 'A' * 100000
    with pytest.raises(s.InvalidMint, match='account_size_limit'):
        s.parse_mint_account(MINT, a)
    fee = bytes(72) + struct.pack('<QQH', 0, 0, 10001) + bytes(18)
    with pytest.raises(s.InvalidMint, match='invalid_transfer_fee'):
        parse(extended(tlv(1, fee)))
