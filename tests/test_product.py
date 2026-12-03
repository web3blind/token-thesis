"""Behavioral regressions for independently reviewed product failures. Synthetic data only."""
import copy
import json
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
import os
import time
import pytest
from test_service import FakeClient, MINT, OTHER
from token_thesis.core import observation_freshness, compare_conditions, validate_conditions
from token_thesis.service import Research, ConfigurationError
from token_thesis.store import Store
from token_thesis.report import render, html_report
from token_thesis.web import extract_page, fetch_page


class Mutable(FakeClient):
    def __init__(self):super().__init__();self.overrides={}
    def get(self,path,params=None):
        if path in self.overrides:return copy.deepcopy(self.overrides[path])
        return super().get(path,params)


def research(tmp_path):return Research(Mutable(),Store(tmp_path))
PREFIX='/onchain/networks/solana/tokens/'+MINT

@pytest.mark.parametrize('bad',[{},False,0,'',{'price_usd':'1'},[{'metric':'price','op':[],'value':'1'}]])
def test_invalid_falsey_conditions_never_drop_silently(tmp_path,bad):
    r=research(tmp_path)
    with pytest.raises(ValueError):r.analyze(MINT,conditions=bad,fetch_sources=False)
    assert not r.store.list()

@pytest.mark.parametrize('before,after,expected',[
 ('2026-12-03T00:00:00Z','2026-12-02T00:00:00Z','regressed'),
 ('2026-12-03T00:00:00Z','2026-12-03T00:00:00Z','repeated'),
 ('bad','2026-12-03T00:00:00Z','invalid_timestamp'),
 (None,'2026-12-03T00:00:00Z','missing_timestamp'),
 ('2026-12-03T00:00:00Z','bad','invalid_timestamp'),
 ('2026-12-03T00:00:00Z','2026-12-03T00:00:00.1Z','advanced'),
 ('2026-12-03T01:00:00+01:00','2026-12-03T00:00:00Z','repeated')])
def test_timestamp_order_is_semantic(before,after,expected):
    assert observation_freshness(after,before,has_baseline=True)==expected


def test_pool_threshold_transition_does_not_hide_scope_change():
    def s(value,scope):return {'metrics':{'pool':{'value':value,'scope':scope,'unit':'USD','source':'pools','upstream_at':None}},'conditions':[{'metric':'pool','op':'>=','value':'500'}]}
    _,d=compare_conditions(s('450','set:A'),s('550','set:B'))
    assert d[0]['status']=='passed' and d[0]['previous_status']=='failed'
    assert d[0]['comparison_status']=='not_comparable'
    assert d[0]['previous_scope']=='set:A' and d[0]['scope']=='set:B'

@pytest.mark.parametrize('part',['holders','candles','metadata','pools','supply_breakdown'])
def test_non_scalar_evidence_change_is_detected(tmp_path,part):
    r=research(tmp_path)
    r.client.overrides[PREFIX+'/top_holders']={'data':{'attributes':{'holders':[{'address':OTHER,'percentage':'50'}],'last_updated_at':'2026-01-01T00:00:00Z'}}}
    r.client.overrides[PREFIX+'/ohlcv/day']={'data':{'attributes':{'ohlcv_list':[[100,1,2,1,2,10]]}}}
    r.client.overrides['/coins/solana/contract/'+MINT]={'id':'abc','platforms':{'solana':MINT},'has_supply_breakdown':True}
    r.client.overrides['/coins/abc/supply_breakdown']={'supply_data':{'total_supply':'100'}}
    a=r.analyze(MINT,fetch_sources=False)
    if part=='holders':r.client.overrides[PREFIX+'/top_holders']['data']['attributes']['holders'][0]['address']=MINT
    elif part=='candles':r.client.overrides[PREFIX+'/ohlcv/day']['data']['attributes']['ohlcv_list'][0][4]=1
    elif part=='metadata':
        d=r.client.get(PREFIX+'/info');d['data']['attributes']['twitter_handle']='changed';r.client.overrides[PREFIX+'/info']=d
    elif part=='pools':
        d=r.client.get(PREFIX+'/pools');d['data'][0]['attributes']['volume_usd']['h24']='30';r.client.overrides[PREFIX+'/pools']=d
    else:r.client.overrides['/coins/abc/supply_breakdown']['supply_data']['total_supply']='90'
    b=r.recheck(a['id'],fetch_sources=False)
    assert b['comparison']['evidence'][part] and b['needs_reassessment']


def test_recheck_lineage_and_prior_prose_survive_restart(tmp_path):
    r=research(tmp_path);a=r.analyze(MINT,fetch_sources=False);t=r.save_thesis(a['id'],'A source-linked economic conclusion.',['token'])
    b=r.recheck(t['id'],fetch_sources=False);saved=Store(tmp_path).load(b['analysis']['id'])
    assert saved['comparison']['baseline_id']==t['id'] and saved['comparison']['current_id']==saved['id']
    c=research(tmp_path).recheck(saved['id'],fetch_sources=False)
    assert c['previous_assessment']['text']==t['assessment']['text']
    assert c['previous_assessment_id']==t['id']


def test_comparison_failure_does_not_commit_a_fake_recheck(tmp_path,monkeypatch):
    r=research(tmp_path);a=r.analyze(MINT,fetch_sources=False)
    def fail(*args):raise ValueError('synthetic comparison failure')
    monkeypatch.setattr('token_thesis.service.compare',fail)
    with pytest.raises(ValueError):r.recheck(a['id'],fetch_sources=False)
    assert len(r.store.list())==1

@pytest.mark.parametrize('suffix',['/info','/pools','/top_holders','/ohlcv/day'])
@pytest.mark.parametrize('payload',[{'data':None},{'data':[]},{'data':{'attributes':None}}])
def test_malformed_optional_response_does_not_lose_verified_identity(tmp_path,suffix,payload):
    r=research(tmp_path);r.client.overrides[PREFIX+suffix]=payload
    a=r.analyze(MINT,fetch_sources=False)
    assert a['mint']==MINT and a['id']
    name={'/info':'info','/pools':'pools','/top_holders':'holders','/ohlcv/day':'history'}[suffix]
    assert next(x for x in a['sources'] if x['id']==name)['status']=='unavailable'
    with pytest.raises(ValueError):r.save_thesis(a['id'],'Cannot cite empty evidence.',[name])


def test_empty_document_not_claimed_as_a_reading(tmp_path,monkeypatch):
    monkeypatch.setattr('token_thesis.service.fetch_page',lambda u:{'url':u,'text':'','links':[]})
    a=research(tmp_path).analyze(MINT,project_urls=['https://example.org'])
    assert a['documents'][0]['status']=='unavailable'


def test_discovered_homepage_is_rediscovered_but_explicit_url_is_preserved(tmp_path,monkeypatch):
    monkeypatch.setattr('token_thesis.service.fetch_page',lambda u:{'url':u,'text':'A document','links':[]})
    r=research(tmp_path)
    d=r.client.get(PREFIX+'/info');d['data']['attributes']['websites']=['https://a.example'];r.client.overrides[PREFIX+'/info']=d
    a=r.analyze(MINT);explicit=r.analyze(MINT,project_urls=['https://chosen.example'])
    r.client.overrides[PREFIX+'/info']['data']['attributes']['websites']=['https://b.example']
    b=r.recheck(a['id']);c=r.recheck(explicit['id'])
    assert b['analysis']['project_urls']==['https://b.example'] and b['comparison']['documents_changed']
    assert c['analysis']['project_urls']==['https://chosen.example']


def test_full_text_digest_changes_beyond_excerpt_boundary():
    a=extract_page('<p>'+'a'*17000+'X</p>','https://example.org')
    b=extract_page('<p>'+'a'*17000+'Y</p>','https://example.org')
    assert a['text']==b['text'] and a['text_truncated']
    assert a['content_sha256']!=b['content_sha256']


def test_remote_image_markdown_and_html_are_inert(tmp_path):
    r=research(tmp_path);a=r.analyze(MINT,fetch_sources=False)
    a['name']='![pixel](https://evil.example/track) <script>bad</script>'
    a['documents']=[{'requested_url':'https://example.org','url':'https://example.org','status':'available','text':'![pixel](https://evil.example/track) <script>bad</script>'}]
    m=render(a);h=html_report(a)
    assert '![pixel](https://evil.example/track)' not in m
    assert '<script>' not in h and '<img' not in h
    assert "img-src &#x27;none&#x27;" not in h  # CSP itself is markup, source content is not.
    assert 'img-src' in h and 'What changed' not in h


def test_binary_float_threshold_is_refused_before_it_can_round():
    with pytest.raises(ValueError):
        validate_conditions([{'metric':'price_usd','op':'>=','value':1.5}])


def test_source_wall_clock_deadline_terminates_its_owned_process(monkeypatch):
    monkeypatch.setattr('token_thesis.web._worker_command',lambda:[sys.executable,'-c','import time; time.sleep(10)'])
    before=time.monotonic()
    with pytest.raises(ValueError,match='wall-clock'):fetch_page('https://example.org',timeout=0.15)
    assert time.monotonic()-before<3


def test_offline_cli_thesis_and_exact_decimal_threshold(tmp_path):
    r=research(tmp_path);a=r.analyze(MINT,fetch_sources=False);text=tmp_path/'thesis.txt';text.write_text('Locally saved reasoning.')
    env=os.environ.copy();env.pop('COINGECKO_API_KEY',None)
    base=[sys.executable,'-m','token_thesis.cli','--env-file',str(tmp_path/'missing.env'),'--state-dir',str(tmp_path)]
    p=subprocess.run(base+['save-thesis',a['id'],str(text),'--ref','token'],capture_output=True,text=True,env=env)
    assert p.returncode==0 and json.loads(p.stdout)['assessment']['text']=='Locally saved reasoning.'
    # CLI JSON decimal parser keeps this boundary exact; service rejects a malformed falsey object before attempting credentials.
    parsed=json.loads('[{"metric":"price_usd","op":">=","value":0.50000000000000001}]',parse_float=Decimal)
    b=r.analyze(MINT,conditions=validate_conditions(parsed),fetch_sources=False)
    assert b['condition_results'][0]['status']=='failed'
    p=subprocess.run(base+['analyze',MINT,'--conditions','{}','--no-web'],capture_output=True,text=True,env=env)
    assert p.returncode==1 and not p.stdout
