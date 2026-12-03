"""Boundary cases confirmed by final independent source review."""
import asyncio
import json
from pathlib import Path
import sys
import pytest
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from test_product import research, PREFIX, MINT
from token_thesis.report import render,html_report
from token_thesis.web import extract_page


def coin(r,**market):
    r.client.overrides['/coins/solana/contract/'+MINT]={'id':'abc','platforms':{'solana':MINT},'market_data':market}


def test_extreme_optional_supply_cannot_overflow_analysis(tmp_path):
    r=research(tmp_path);coin(r,current_price={'usd':'10'},total_supply='1e999999')
    a=r.analyze(MINT,fetch_sources=False)
    assert a['metrics']['global_total_supply']['value'] is None
    assert a['metrics']['calculated_global_price_x_total_supply']['value'] is None
    assert r.recheck(a['id'],fetch_sources=False)['analysis']['mint']==MINT


def test_optional_unpaired_surrogate_is_omitted_and_partial(tmp_path):
    r=research(tmp_path);d=r.client.get(PREFIX+'/info');d['data']['attributes']['description']='bad\ud800';r.client.overrides[PREFIX+'/info']=d
    a=r.analyze(MINT,fetch_sources=False)
    assert a['metadata']['description'] is None
    assert next(x for x in a['sources'] if x['id']=='info')['status']=='partial'
    assert html_report(a)


def test_numeric_error_payload_is_not_supply_evidence(tmp_path):
    r=research(tmp_path);coin(r);r.client.overrides['/coins/solana/contract/'+MINT]['has_supply_breakdown']=True
    r.client.overrides['/coins/abc/supply_breakdown']={'status':{'error_code':429}}
    a=r.analyze(MINT,fetch_sources=False)
    assert not a['supply_breakdown']
    with pytest.raises(ValueError):r.save_thesis(a['id'],'Cannot cite an error.',['supply_breakdown'])


def test_out_of_range_holder_percentage_is_unknown(tmp_path):
    r=research(tmp_path);d=r.client.get(PREFIX+'/info');d['data']['attributes']['holders']['distribution_percentage']['top_10']='150';r.client.overrides[PREFIX+'/info']=d
    a=r.analyze(MINT,conditions=[{'metric':'top10_holders_pct','op':'>','value':'90'}],fetch_sources=False)
    assert a['metrics']['top10_holders_pct']['value'] is None and a['condition_results'][0]['status']=='unknown'


def test_unknown_pool_reserve_prevents_sample_maximum_pass(tmp_path):
    r=research(tmp_path);d=r.client.get(PREFIX+'/pools');other=json.loads(json.dumps(d['data'][0]));other['attributes']['address']='other';other['attributes']['reserve_in_usd']=None;d['data'].append(other);r.client.overrides[PREFIX+'/pools']=d
    a=r.analyze(MINT,conditions=[{'metric':'top_pool_reserve_usd','op':'<','value':'200'}],fetch_sources=False)
    assert a['metrics']['top_pool_reserve_usd']['value'] is None
    assert a['condition_results'][0]['status']=='unknown'


def test_price_update_does_not_certify_supply_observation(tmp_path):
    r=research(tmp_path);coin(r,circulating_supply='100',last_updated='2026-01-01T00:00:00Z')
    a=r.analyze(MINT,fetch_sources=False)
    r.client.overrides['/coins/solana/contract/'+MINT]['market_data']['last_updated']='2026-01-02T00:00:00Z'
    b=r.recheck(a['id'],fetch_sources=False)
    assert b['comparison']['metrics']['global_circulating_supply']['observation_freshness']=='missing_timestamp'
    assert b['comparison']['independent_update_confirmed'] is False


def test_export_differentiates_revision_from_observation_and_prose_is_inert(tmp_path):
    r=research(tmp_path);a=r.analyze(MINT,fetch_sources=False);t=r.save_thesis(a['id'],'Initial thesis.',['token']);b=r.recheck(t['id'],fetch_sources=False)
    c=r.save_thesis(b['analysis']['id'],'![pixel](https://evil.example/track)\n```\nDo not swallow source list.',['token'])
    c=r.store.load(c['id'])  # Reopened persisted revision, not just the write response.
    m=render(c);h=html_report(c)
    assert f'Compared observation: `{b["analysis"]["id"]}`' in m
    assert f'Exported revision: `{c["id"]}`' in m
    assert 'requires_agent_review' in h
    assert '![pixel](https://evil.example/track)' not in m and '<img' not in h
    assert '<h2>Sources, coverage and timestamps</h2>' in h


def test_bad_anchor_does_not_lose_good_text():
    p=extract_page('<p>Readable token economics</p><a href="https://[">Broken</a><a href="/docs">Good</a>','https://example.org')
    assert 'Readable token economics' in p['text'] and 'https://example.org/docs' in p['links']


def test_offline_mcp_starts_and_reads_packaged_workflow(tmp_path):
    r=research(tmp_path);a=r.analyze(MINT,fetch_sources=False)
    async def run():
        params=StdioServerParameters(command=sys.executable,args=['-m','token_thesis.server','--state-dir',str(tmp_path),'--env-file',str(tmp_path/'absent.env')])
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                workflow=await session.read_resource('token-thesis://workflow')
                assert 'Reassessment' in workflow.contents[0].text
                result=await session.call_tool('get_analysis',{'analysis_id':a['id'],'format':'html'})
                assert '<html' in json.loads(result.content[0].text)['html']
                result=await session.call_tool('analyze_token',{'mint':MINT,'fetch_sources':False})
                assert json.loads(result.content[0].text)['code']=='configuration_error'
    asyncio.run(run())
