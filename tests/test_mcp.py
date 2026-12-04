import asyncio
import json
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

MINT='So11111111111111111111111111111111111111112'

def unpack(r):
    assert not r.isError
    return json.loads(r.content[0].text)

def test_actual_stdio_protocol_round_trip(tmp_path):
    async def run():
        params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name('fixture_mcp.py')),str(tmp_path)])
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                listing=await session.list_tools()
                assert {'resolve_token','analyze_token','recheck_analysis','list_analyses','get_analysis','fetch_project_source'} <= {t.name for t in listing.tools}
                resolved=unpack(await session.call_tool('resolve_token',{'query':'ABC'}))
                assert resolved['requires_selection']
                a=unpack(await session.call_tool('analyze_token',{'mint':MINT,'fetch_sources':False}))
                assert a['mint']==MINT and a['id']
                listing=unpack(await session.call_tool('list_analyses',{}))
                assert listing['analyses'][0]['id']==a['id']
                shown=unpack(await session.call_tool('get_analysis',{'analysis_id':a['id'],'format':'markdown'}))
                assert 'CoinGecko' in shown['markdown']
                t=unpack(await session.call_tool('save_thesis',{'analysis_id':a['id'],'thesis':'Unlocks remain unverified. [token]','evidence_refs':['token']}))
                assert t['id']!=a['id'] and t['assessment']['text_characters']
                saved=unpack(await session.call_tool('get_analysis',{'analysis_id':t['id'],'section':'assessment'}))
                assert saved['value']['text']=='Unlocks remain unverified. [token]'
                checked=unpack(await session.call_tool('recheck_analysis',{'analysis_id':t['id'],'fetch_sources':False}))
                assert checked['comparison']['baseline_id']==t['id']
                assert checked['assessment_review']=='requires_agent_review'
                bad=unpack(await session.call_tool('get_analysis',{'analysis_id':'../../.env'}))
                assert 'error' in bad
                refused=unpack(await session.call_tool('fetch_project_source',{'url':'file:///etc/passwd'}))
                assert 'error' in refused
    asyncio.run(run())
