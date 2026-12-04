"""Real MCP SDK stdio and restart, with explicitly synthetic observations."""
import asyncio
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from token_thesis.server import MCP_RESPONSE_CHAR_BUDGET
from test_mcp import unpack
from test_service import MINT


def test_investor_stdio_recheck_restart_focused_data_and_old_state(tmp_path):
    async def run(reopen=None):
        params = StdioServerParameters(command=sys.executable,
            args=[str(Path(__file__).with_name('fixture_investor_mcp.py')), str(tmp_path)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                async def call(name, args):
                    result = await session.call_tool(name, args)
                    assert len(result.model_dump_json()) <= MCP_RESPONSE_CHAR_BUDGET
                    return unpack(result)
                if reopen:
                    old, current = reopen
                    a = await call('get_analysis', {'analysis_id': old})
                    b = await call('get_analysis', {'analysis_id': current})
                    assert a['investor_evidence']['markets']['ranked_markets'][0]['cost_to_move_down_usd'] == '80'
                    assert b['investor_evidence']['markets']['ranked_markets'][0]['cost_to_move_down_usd'] == '90'
                    focused = await call('get_analysis', {'analysis_id': old, 'section': 'investor_details.holders_history.raw_points'})
                    assert focused['total'] == 2 and focused['value'][0][1] == 100
                    return
                assert len((await session.list_tools()).tools) == 14
                a = await call('analyze_token', {'mint': MINT, 'fetch_sources': False})
                assert 'investor_details' not in a
                assert 'investor_details' in a['response_projection']['focused_sections']
                focused = await call('get_analysis', {'analysis_id': a['id'], 'section': 'investor_details.market_tickers.rows'})
                assert focused['value'][0]['raw']['cost_to_move_down_usd'] == '80'
                saved = await call('save_thesis', {'analysis_id': a['id'], 'thesis': 'Synthetic depth evidence; unlocks unverified.',
                                                 'evidence_refs': ['market_tickers', 'holders_history']})
                result = await call('recheck_analysis', {'analysis_id': saved['id'], 'fetch_sources': False})
                assert result['comparison']['evidence']['investor']
                assert result['comparison']['independent_update_confirmed'] is False
                assert result['assessment_review'] == 'requires_agent_review'
                assert 'assessment' not in result['analysis']
                return a['id'], result['analysis']['id']
    identifiers = asyncio.run(run())
    asyncio.run(run(identifiers))
