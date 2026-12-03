import copy
import pytest
from token_thesis.service import Research
from token_thesis.store import Store
from token_thesis.client import APIError

MINT='So11111111111111111111111111111111111111112'
OTHER='11111111111111111111111111111111'

class FakeClient:
    def __init__(self):self.missing=False;self.wrong=False
    def get(self,path,params=None):
        if 'search/pools' in path:
            return {'included':[{'type':'token','attributes':{'address':MINT,'symbol':'ABC','name':'A'}},{'type':'token','attributes':{'address':OTHER,'symbol':'ABC','name':'B'}}]}
        if '/coins/' in path:raise APIError(404)
        if path.endswith('/info'):
            return {'data':{'attributes':{'address':MINT,'websites':[], 'holders':{'count':12,'distribution_percentage':{'top_10':'50'},'last_updated':'2026-01-01T00:00:00Z'}}}}
        if path.endswith('/pools'):
            return {'data':[{'id':'solana_pool','attributes':{'address':'pool','reserve_in_usd':'100','volume_usd':{'h24':'20'}},'relationships':{'base_token':{'data':{'id':'solana_'+MINT}},'quote_token':{'data':{'id':'solana_'+OTHER}}}}]}
        if path.endswith('/top_holders'):raise APIError(403)
        if '/ohlcv/' in path:raise APIError(404)
        if self.missing:raise APIError(429)
        return {'data':{'attributes':{'address':OTHER if self.wrong else MINT,'symbol':'ABC','name':'A','price_usd':'0.5','normalized_total_supply':'100','fdv_usd':'50','market_cap_usd':None,'total_reserve_in_usd':'35','volume_usd':{'h24':'10'},'decimals':9}}}

def research(tmp_path):return Research(FakeClient(),Store(tmp_path))

def test_ambiguous_search_never_chooses_first(tmp_path):
    r=research(tmp_path).resolve('ABC')
    assert r['requires_selection'] and len(r['candidates'])==2

def test_search_does_not_accept_substring_ticker(tmp_path):
    r=research(tmp_path).resolve('AB');assert not r['candidates']

def test_analyze_persists_missing_and_partial_facts(tmp_path):
    s=research(tmp_path).analyze(MINT,fetch_sources=False)
    assert s['metrics']['market_cap_usd']['value'] is None
    assert s['metrics']['token_reserve_usd']['value']=='35'
    assert s['metrics']['sampled_pool_tvl_usd']['value']=='100'
    assert s['metrics']['top10_holders_pct']['value']=='50'
    assert s['coverage']['unlocks']['status']=='not_established'
    assert s['coverage']['value_capture']['status']=='not_established'
    assert s['holders']['status']=='unavailable'
    assert any(x['http_status']==403 for x in s['sources'])
    assert len(Store(tmp_path).list())==1

def test_analyze_refuses_ticker(tmp_path):
    with pytest.raises(ValueError):research(tmp_path).analyze('ABC',fetch_sources=False)

def test_primary_identity_failure_does_not_save_snapshot(tmp_path):
    r=research(tmp_path);r.client.missing=True
    with pytest.raises(APIError):r.analyze(MINT,fetch_sources=False)
    assert not r.store.list()

def test_mismatched_response_identity_refused(tmp_path):
    r=research(tmp_path);r.client.wrong=True
    with pytest.raises(ValueError):r.analyze(MINT,fetch_sources=False)
    assert not r.store.list()

def test_recheck_keeps_original_conditions_and_new_identity(tmp_path):
    r=research(tmp_path);a=r.analyze(MINT,conditions=[{'metric':'price_usd','op':'<=','value':'0.1'}],fetch_sources=False)
    b=r.recheck(a['id'],fetch_sources=False)
    assert b['analysis']['id']!=a['id']
    assert b['analysis']['condition_results'][0]['status']=='failed'
    assert r.store.load(a['id'])==a
    assert b['needs_reassessment'] is True

def test_recheck_reports_lost_evidence_without_fake_delta(tmp_path):
    r=research(tmp_path);a=r.analyze(MINT,fetch_sources=False)
    r.client.missing=True
    with pytest.raises(APIError):r.recheck(a['id'],fetch_sources=False)
    assert len(r.store.list())==1

def test_saved_thesis_is_new_revision_and_needs_review(tmp_path):
    r=research(tmp_path);a=r.analyze(MINT,fetch_sources=False)
    t=r.save_thesis(a['id'],'Liquidity is observable; unlocks remain unverified. [token]',['token'])
    assert t['id']!=a['id'] and 'assessment' not in r.store.load(a['id'])
    assert t['assessment']['kind']=='agent_interpretation_not_provider_fact'
    b=r.recheck(t['id'],fetch_sources=False)
    assert b['previous_assessment']['text']==t['assessment']['text']
    assert b['assessment_review']=='requires_agent_review'
    assert 'assessment' not in b['analysis']

@pytest.mark.parametrize('refs',[[],['invented'],['holders'],['https://not-read.example']])
def test_thesis_requires_available_evidence(tmp_path,refs):
    r=research(tmp_path);a=r.analyze(MINT,fetch_sources=False)
    with pytest.raises(ValueError):r.save_thesis(a['id'],'A claim',refs)

def test_unknown_upstream_time_cannot_confirm_fresh_condition(tmp_path):
    r=research(tmp_path);a=r.analyze(MINT,conditions=[{'metric':'price_usd','op':'>','value':'0'}],fetch_sources=False)
    b=r.recheck(a['id'],fetch_sources=False)
    assert b['needs_reassessment'] is True
    assert b['comparison']['independent_update_confirmed'] is False


def test_invalid_condition_rejected_before_fetch(tmp_path):
    with pytest.raises(ValueError):research(tmp_path).analyze(MINT,conditions=[{'metric':'price_usd','op':'bad','value':'1'}],fetch_sources=False)

def test_failed_source_is_explicit_not_a_fake_read(tmp_path,monkeypatch):
    r=research(tmp_path)
    def fail(url):raise ValueError('Source exceeds the 500 KB fetch limit.')
    monkeypatch.setattr('token_thesis.service.fetch_page',fail)
    a=r.analyze(MINT,project_urls=['https://example.org'],fetch_sources=True)
    assert a['documents'][0]['status']=='unavailable' and 'text' not in a['documents'][0]
