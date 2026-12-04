"""Opt-in REAL CoinGecko + stdio MCP smoke. Does not publish or trade."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

MINT='DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263'


def unpack(result):
    if result.isError:
        raise RuntimeError('MCP protocol call returned an error.')
    d=json.loads(result.content[0].text)
    if 'error' in d:
        raise RuntimeError('Research tool returned an explicit unavailable result.')
    return d


async def run(args):
    params=StdioServerParameters(command=sys.executable,args=['-m','token_thesis.server','--env-file',str(Path(args.env_file).resolve()),'--state-dir',str(Path(args.state_dir).resolve())])
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools=await session.list_tools()
            names={t.name for t in tools.tools}
            assert {'resolve_token','analyze_token','save_thesis','recheck_analysis','get_analysis','list_analyses','fetch_project_source'}<=names
            resolved=unpack(await session.call_tool('resolve_token',{'query':'BONK'}))
            assert any(x['mint']==MINT for x in resolved['candidates'])
            a=unpack(await session.call_tool('analyze_token',{'mint':MINT,'fetch_sources':True}))
            assert a['mint']==MINT and a['metrics']['price_usd']['value'] is not None
            thesis='Market/pool and holder evidence is available in this snapshot. These data do not establish original insider allocation, unlock schedules, product revenue or holder cash-flow rights. Reassess with cited primary documents before forming an investment conclusion. [token, pools, info]'
            t=unpack(await session.call_tool('save_thesis',{'analysis_id':a['id'],'thesis':thesis,'evidence_refs':['token','pools','info']}))
            b=unpack(await session.call_tool('recheck_analysis',{'analysis_id':t['id'],'fetch_sources':True}))
            assert b['comparison']['baseline_id']==t['id'] and b['assessment_review']=='requires_agent_review'
            report=unpack(await session.call_tool('get_analysis',{'analysis_id':t['id'],'format':'markdown'}))
            assert 'CoinGecko' in report['markdown']
            recent=unpack(await session.call_tool('list_analyses',{'limit':10}))
            assert any(x['id']==b['analysis']['id'] for x in recent['analyses'])
            project_source=unpack(await session.call_tool('fetch_project_source',{'url':'https://www.bonkcoin.com/about'}))
            assert project_source.get('untrusted') is True and project_source.get('text')
            (Path(args.state_dir)/'live-project-source.json').write_text(json.dumps(project_source,ensure_ascii=False,indent=2))
            exercised={'resolve_token','analyze_token','save_thesis','recheck_analysis','get_analysis','list_analyses','fetch_project_source'}
            receipt={'status':'passed','mode':'live_real_CoinGecko_and_MCP_stdio','mint':MINT,'tools_exercised':sorted(exercised),'tools_available':sorted(names),
                     'baseline_id':a['id'],'annotated_id':t['id'],'recheck_id':b['analysis']['id'],
                     'sources':[(x['id'],x['http_status']) for x in a['sources']],
                     'website_statuses':[d['status'] for d in a['documents']],
                     'pool_count':a['pool_sample_count'],'candle_count':a['history']['candle_count'],
                     'independent_update_confirmed':b['comparison']['independent_update_confirmed'],
                     'notes':'No trades, public submission, external messages or claim of complete tokenomics. Immediate recheck can return cached data.'}
            out=Path(args.state_dir)
            (out/'live-mcp-receipt.json').write_text(json.dumps(receipt,indent=2))
            (out/'live-mcp-report.md').write_text(report['markdown'])
            print(json.dumps(receipt,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--env-file',default='.env');p.add_argument('--state-dir',default='state')
    asyncio.run(run(p.parse_args()))
