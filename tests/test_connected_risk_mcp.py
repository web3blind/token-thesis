"""Real MCP protocol + synthetic evidence, covering the connected production risk hooks."""
import asyncio
from decimal import Decimal
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_mcp import unpack
from test_service import MINT
from test_risk_integration import H1, H2, URL


def test_connected_risk_attribution_recheck_and_restart(tmp_path):
    async def session_run(reopen=None):
        params=StdioServerParameters(command=sys.executable,
            args=[str(Path(__file__).with_name('fixture_risk_mcp.py')),str(tmp_path)])
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                async def call(name, args):
                    return unpack(await session.call_tool(name,args))
                if reopen:
                    r=await call('get_analysis',{'analysis_id':reopen})
                    assert r['mint_controls']['status']=='ok'
                    previous=await call('get_analysis',{'analysis_id':reopen,'section':'previous_assessment'})
                    assert previous['value']['text']=='Synthetic retained hook authority; not a safe-token verdict.'
                    assert r['holder_concentration']['excluded_staking_count']==0
                    return
                tools={t.name for t in (await session.list_tools()).tools}
                assert {'attribute_holders','begin_research_pass','read_document','search_document'}<=tools
                a=await call('analyze_token',{'mint':MINT,'project_urls':[URL]})
                assert a['metadata']['token_decimals']==6
                assert a['mint_controls']['controls']['transfer_hook']['can_update_program'] is True
                found=await call('search_document',{'analysis_id':a['id'],'url':URL,'query':H1,'context':18})
                citation=found['matches'][0]['citation']
                entry={'category':'staking','confirmed':True,'notes':'Synthetic host confirmation, not independent truth.',
                       'evidence_refs':[citation]}
                b=await call('attribute_holders',{'analysis_id':a['id'],'attributions':{H1:entry},'attributed_to':'synthetic-host'})
                assert b['holder_concentration']['excluded_staking_count']==1
                assert Decimal(b['holder_concentration']['metrics']['observed_nonstaking_subset_percent_total_supply'])==Decimal('30')
                assert b['metrics']['top10_holders_pct']['value']==a['metrics']['top10_holders_pct']['value']
                before=await call('list_analyses',{})
                refused=await call('attribute_holders',{'analysis_id':b['id'],'attributions':{H2:entry},'attributed_to':'synthetic-host'})
                assert 'error' in refused
                assert await call('list_analyses',{})==before
                t=await call('save_thesis',{'analysis_id':b['id'],
                    'thesis':'Synthetic retained hook authority; not a safe-token verdict.',
                    'evidence_refs':['solana_controls',citation]})
                r=await call('recheck_analysis',{'analysis_id':t['id']})
                assert r['comparison']['solana_controls_observation_freshness']['status']=='advanced'
                assert r['comparison']['solana_controls_observation_freshness']['confirms_price_freshness'] is False
                assert r['comparison']['independent_update_confirmed'] is False
                current=r['analysis']
                assert current['holder_concentration']['excluded_staking_count']==0
                assert current['holder_attribution_count']==0
                assert current['holder_attribution_history_count']>0
                assert r['assessment_review']=='requires_agent_review'
                assert (await call('get_analysis',{'analysis_id':b['id']}))['holder_concentration']['excluded_staking_count']==1
                renewed=await call('begin_research_pass',{'analysis_id':current['id'],
                    'purpose':'Review the next separately scoped market observation'})
                assert renewed['market_observed_at']==current['market_observed_at']
                assert renewed['research_budget']['root_id']!=current['research_budget']['root_id']
                assert renewed['mint_controls']['provenance']['slot']==current['mint_controls']['provenance']['slot']
                return current['id']
    rid=asyncio.run(session_run())
    asyncio.run(session_run(rid))
