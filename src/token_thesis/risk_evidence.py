"""Read-only risk evidence adapter. Agent classifications are not verified truth.

Research integration is deliberately explicit: collect after market normalization,
refresh annotations before saving revisions, and compare semantic controls separately
from RPC slot freshness. No market data is fetched by holder attribution.
"""
from copy import deepcopy
from decimal import localcontext
import re

from .core import now, number, timestamp, validate_mint
from .evidence import invalidate, research_status
from .solana_risk import ENDPOINTS, probe_mint_controls, summarize_holder_concentration

CATEGORIES = frozenset(('staking', 'exchange', 'liquidity_pool', 'vesting', 'treasury', 'custodian', 'unknown'))
U64_MAX = 2**64 - 1


def _atomic(value, decimals):
    # Refuse binary floats and exponent tricks before scaling or formatting.
    if isinstance(value, float):
        raise ValueError('Binary-float holder/supply quantities are not exact evidence.')
    n = number(value)
    exponent = n.as_tuple().exponent if n is not None else None
    if n is None or len(n.as_tuple().digits) > 256 or type(exponent) is not int or not -400 <= exponent <= 400:
        raise ValueError('Invalid bounded token quantity.')
    with localcontext() as ctx:
        ctx.prec = 600
        raw = n.scaleb(decimals)
        if raw != raw.to_integral_value() or not 0 <= raw <= U64_MAX:
            raise ValueError('Token quantity must normalize exactly to unsigned u64 units.')
        return str(int(raw))


def normalize_holder_sample(snapshot):
    """Use ONLY Solana token-scoped normalized supply and exact holder UI amounts."""
    mint = validate_mint(snapshot['mint'])
    if snapshot.get('network') != 'solana':
        raise ValueError('Solana holder scope required.')
    controls = snapshot.get('mint_controls', {})
    cg_decimals = snapshot.get('metadata', {}).get('token_decimals')
    rpc_decimals = controls.get('decimals') if controls.get('status') == 'ok' else None
    if cg_decimals is not None and (type(cg_decimals) is not int or not 0 <= cg_decimals <= 255):
        raise ValueError('Invalid CoinGecko token decimals.')
    if rpc_decimals is not None and (type(rpc_decimals) is not int or not 0 <= rpc_decimals <= 255):
        raise ValueError('Invalid RPC token decimals.')
    if cg_decimals is not None and rpc_decimals is not None and cg_decimals != rpc_decimals:
        raise ValueError('CoinGecko/RPC decimals mismatch.')
    decimals = cg_decimals if cg_decimals is not None else rpc_decimals
    if decimals is None:
        raise ValueError('Token decimals unavailable; UI units cannot be normalized.')
    metric = snapshot.get('metrics', {}).get('solana_total_supply', {})
    if (metric.get('source') != 'token' or metric.get('unit') != 'tokens'
            or metric.get('scope') != 'solana:' + mint):
        raise ValueError('Same-mint Solana token-side normalized supply required, not global coin supply.')
    supply = _atomic(metric.get('value'), decimals)
    if not int(supply):
        raise ValueError('Positive same-mint supply required.')
    holders = snapshot.get('holders', {})
    if holders.get('status') not in ('available', 'partial'):
        raise ValueError('Holder source unavailable.')
    data = holders.get('data', {})
    rows = data.get('holders', data.get('top_holders'))
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
        raise ValueError('Nonempty bounded observed holder sample required.')
    normalized, leads = [], []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Malformed holder row.')
        address = validate_mint(row.get('address'))
        normalized.append({'address': address, 'balance_raw': _atomic(row.get('amount'), decimals)})
        if row.get('label') is not None:
            leads.append({'address': address, 'label': str(row['label'])[:500],
                          'kind': 'unverified_provider_label_not_attribution'})
    source = next((s for s in snapshot.get('sources', []) if s.get('id') == 'holders'), {})
    upstream = data.get('last_updated_at', source.get('upstream_at'))
    retrieved = source.get('retrieved_at')
    observed = upstream if timestamp(upstream) is not None else retrieved
    if timestamp(observed) is None:
        raise ValueError('Holder observation/retrieval timestamp unavailable.')
    return {'rows': normalized, 'total_supply': supply, 'decimals': decimals, 'mint': mint,
            'observed_at': observed, 'provider_labels': leads,
            'timing': {'holders_upstream_at': upstream, 'holders_retrieved_at': retrieved,
                       'holders_observation_basis': 'upstream' if observed == upstream else 'retrieval_only',
                       'supply_upstream_at': metric.get('upstream_at'),
                       'supply_retrieved_at': metric.get('retrieved_at'),
                       'rpc_slot': controls.get('provenance', {}).get('slot'),
                       'warning': 'Holder upstream time, token supply retrieval and RPC slot may be nonsynchronous; not an atomic chain snapshot.'}}


def holder_summary(snapshot):
    try:
        normalized = normalize_holder_sample(snapshot)
        result = summarize_holder_concentration(normalized['rows'], normalized['total_supply'],
            snapshot.get('holder_attributions', {}), decimals=normalized['decimals'],
            observed_at=normalized['observed_at'], mint=normalized['mint'])
        result.update(timing=normalized['timing'], provider_labels=normalized['provider_labels'],
                      denominator_source='token:solana_total_supply',
                      attribution_kind='agent_attribution_not_verified_truth')
        return result
    except (ValueError, KeyError, TypeError, ArithmeticError) as error:
        # Only bounded local validation messages; never expose transport exceptions.
        return {'status': 'unavailable', 'reason': str(error)[:250],
                'limitations': ['Missing/inconsistent units, supply, timestamps or holder coverage is not zero concentration.']}


def semantic_controls(snapshot):
    """Stable control comparison: no balance/supply, slot, fetch or account-hash noise."""
    item = snapshot.get('mint_controls', {})
    controls = deepcopy(item.get('controls', {}))
    fee = controls.get('transfer_fee_config')
    if isinstance(fee, dict):
        fee.pop('withheld_amount_raw', None)
    return {'status': item.get('status', 'not_checked'), 'mint': item.get('mint', snapshot.get('mint')),
            'program': item.get('program'), 'decimals': item.get('decimals'), 'controls': controls,
            'reason': item.get('reason') if item.get('status') != 'ok' else None}


def control_slot_freshness(old, new):
    """Chain control evidence freshness ONLY; never market/price freshness."""
    a, b = old.get('mint_controls', {}), new.get('mint_controls', {})
    ap, bp = a.get('provenance', {}), b.get('provenance', {})
    comparable = (a.get('status') == b.get('status') == 'ok'
                  and a.get('mint') == b.get('mint') and ap.get('genesis_hash')
                  and ap.get('genesis_hash') == bp.get('genesis_hash')
                  and ap.get('commitment') == bp.get('commitment') == 'finalized'
                  and type(ap.get('slot')) is int and type(bp.get('slot')) is int)
    status = ('advanced' if bp['slot'] > ap['slot'] else 'repeated' if bp['slot'] == ap['slot'] else 'regressed') if comparable else 'unavailable'
    return {'status': status, 'old_slot': ap.get('slot'), 'new_slot': bp.get('slot'),
            'scope': 'solana_controls_only', 'confirms_price_freshness': False}


class RiskEvidence:
    """Cooperative mixin; alternatively parent may set instance.control_probe."""
    def __init__(self, *args, control_probe=None, **kwargs):
        self.control_probe = control_probe
        super().__init__(*args, **kwargs)

    def collect_risk_evidence(self, snapshot):
        mint = validate_mint(snapshot['mint'])
        try:
            probe = getattr(self, 'control_probe', None) or probe_mint_controls
            controls = probe(mint)
            if (not isinstance(controls, dict) or controls.get('mint') != mint
                    or controls.get('status') not in ('ok', 'unavailable')):
                raise ValueError('Invalid probe result.')
            controls = deepcopy(controls)
        except Exception:
            controls = {'status': 'unavailable', 'mint': mint, 'reason': 'control_probe_failed',
                        'provenance': {'retrieved_at': now()},
                        'limitations': ['Mint controls unavailable; no safety conclusion.']}
        snapshot['mint_controls'] = controls
        provenance = controls.get('provenance', {})
        rpc = provenance.get('rpc')
        endpoint = rpc if rpc in ENDPOINTS else ENDPOINTS[0]
        source = {'id': 'solana_controls', 'provider': 'Solana RPC', 'endpoint': endpoint,
                  'rpc': rpc, 'parameters': {'mint': mint, 'encoding': 'base64', 'commitment': 'finalized'},
                  'status': 'available' if controls['status'] == 'ok' else 'unavailable',
                  'reason': 'parsed_raw_mint_account' if controls['status'] == 'ok' else controls.get('reason', 'control_probe_unavailable'),
                  'http_status': None, 'retrieved_at': provenance.get('retrieved_at', now()), 'upstream_at': None,
                  'slot': provenance.get('slot'), 'genesis_hash': provenance.get('genesis_hash'),
                  'commitment': provenance.get('commitment')}
        snapshot['sources'] = [s for s in snapshot.get('sources', []) if s.get('id') != 'solana_controls'] + [source]
        snapshot['holder_concentration'] = holder_summary(snapshot)
        return snapshot

    def _checked_holder_attribution(self, snapshot, address, entry, author):
        if not isinstance(entry, dict) or set(entry) != {'category', 'confirmed', 'notes', 'evidence_refs'}:
            raise ValueError('Attribution requires category, confirmed, notes and evidence_refs.')
        category, confirmed, notes, refs = (entry[k] for k in ('category', 'confirmed', 'notes', 'evidence_refs'))
        if not isinstance(category, str) or category not in CATEGORIES or type(confirmed) is not bool:
            raise ValueError('Invalid holder category or confirmation.')
        if not isinstance(notes, str) or not 1 <= len(notes.strip()) <= 2000:
            raise ValueError('Explain attribution or uncertainty in 1–2000 characters.')
        if not isinstance(refs, list) or len(refs) > 12 or (confirmed and not refs):
            raise ValueError('Confirmed attributions require precise citations (maximum 12).')
        authored = now()
        evidence = []
        for ref in refs:
            if not isinstance(ref, dict):
                raise ValueError('Holder attributions require exact document citations, not provider IDs/URLs.')
            self._validate_reference(snapshot, ref)
            doc, artifact = self.store.document(snapshot, ref['requested_url'])
            cited = artifact['text'][ref['start']:ref['end']]
            # Exact subject token, not a prefix/suffix embedded in a different address.
            if not re.search(r'(?<![1-9A-HJ-NP-Za-km-z])' + re.escape(address) + r'(?![1-9A-HJ-NP-Za-km-z])', cited):
                raise ValueError('Cited text must identify this exact holder address.')
            evidence.append({'source': doc['url'], 'observed_at': authored, 'claim': notes.strip(),
                             'subject': address, 'mint': snapshot['mint'],
                             'document_retrieved_at': doc.get('retrieved_at'), 'citation': deepcopy(ref)})
        return {**deepcopy(entry), 'notes': notes.strip(), 'evidence': evidence,
                'subject': address, 'mint': snapshot['mint'], 'attributed_to': author,
                'authored_at': authored, 'kind': 'agent_attribution_not_verified_truth'}

    def attribute_holders(self, analysis_id, attributions, attributed_to):
        if not isinstance(attributed_to, str) or not 1 <= len(attributed_to.strip()) <= 120:
            raise ValueError('Name the responsible host agent (1–120 chars).')
        if not isinstance(attributions, dict) or not 1 <= len(attributions) <= 100:
            raise ValueError('Supply 1–100 observed holder attributions.')
        old = self.store.load(analysis_id)
        normalized = normalize_holder_sample(old)
        known = {row['address'] for row in normalized['rows']}
        if set(attributions) - known:
            raise ValueError('Attribution address not in observed holder sample.')
        checked = {address: self._checked_holder_attribution(old, address, entry, attributed_to.strip())
                   for address, entry in attributions.items()}
        snapshot = deepcopy(old)
        invalidate(snapshot, deepcopy(old), 'Holder attribution/scope revised; agent review required.')
        snapshot.setdefault('holder_attributions', {}).update(checked)
        snapshot['holder_concentration'] = holder_summary(snapshot)
        if snapshot['holder_concentration']['status'] != 'sample_only':
            raise ValueError('Holder sample could not be normalized; no revision saved.')
        snapshot.update(parent_analysis_id=analysis_id, revision_kind='holder_attribution', created_at=now(),
                        market_observed_at=old.get('market_observed_at', old['created_at']))
        research_status(snapshot)
        return self.store.save(snapshot)

    def refresh_holder_attributions(self, snapshot, baseline, *, market_recheck=False):
        """Before save: discard rechecked balances' annotations or lost citation support.

        Preserve old annotations historically, never reapply to a fresh market sample.
        Evidence-only revisions may retain exact still-valid citations.
        """
        active, invalidated = {}, {}
        for address, entry in baseline.get('holder_attributions', {}).items():
            try:
                if market_recheck or entry.get('mint') != snapshot['mint']:
                    raise ValueError('New market sample or token scope.')
                normalized = normalize_holder_sample(snapshot)
                if address not in {r['address'] for r in normalized['rows']}:
                    raise ValueError('Holder absent from sample.')
                self._checked_holder_attribution(snapshot, address,
                    {k: entry[k] for k in ('category', 'confirmed', 'notes', 'evidence_refs')}, entry['attributed_to'])
                active[address] = deepcopy(entry)
            except (ValueError, KeyError, TypeError, OSError, ArithmeticError):
                invalidated[address] = deepcopy(entry)
        snapshot['holder_attributions'] = active
        history = deepcopy(baseline.get('holder_attribution_history', []))
        if invalidated:
            history.append({'origin_analysis_id': baseline.get('id'), 'invalidated_at': now(),
                            'reason': 'new_market_sample' if market_recheck else 'citation_support_or_scope_lost',
                            'attributions': invalidated})
            invalidate(snapshot, deepcopy(baseline), 'Holder attribution support or market sample changed.')
        if history:
            snapshot['holder_attribution_history'] = history
        snapshot['holder_concentration'] = holder_summary(snapshot)
        research_status(snapshot)
        return snapshot
