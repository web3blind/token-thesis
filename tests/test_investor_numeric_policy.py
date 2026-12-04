"""Magnitude policy applies before fixed-point investor report rendering."""
import asyncio
from pathlib import Path
import sys
import pytest
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from token_thesis.investor_evidence import nonnegative
from token_thesis.server import MCP_RESPONSE_CHAR_BUDGET
from test_mcp import unpack
from test_service import MINT


@pytest.mark.parametrize('bad',['1e100000','1e-100000','1e101','1e-101'])
def test_investor_rejects_magnitude_outside_existing_core_policy(bad):
    assert nonnegative(bad) is None


@pytest.mark.parametrize('zero',['0e-1000000000','-0e1000000000','0.0000'])
def test_normalized_zero_is_canonical_without_discarding_raw_observation(zero):
    assert nonnegative(zero)=='0'


def test_actual_mcp_invalid_depth_raw_preserved_reports_survive_restart(tmp_path):
    async def run(identifier=None):
        params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name('fixture_investor_mcp.py')),str(tmp_path),'oversized_depth'])
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                async def call(name,args):
                    result=await session.call_tool(name,args)
                    assert len(result.model_dump_json())<=MCP_RESPONSE_CHAR_BUDGET
                    data=unpack(result)
                    assert 'error' not in data
                    return data
                if identifier is None:
                    snapshot=await call('analyze_token',{'mint':MINT,'fetch_sources':False})
                    identifier=snapshot['id']
                else:snapshot=await call('get_analysis',{'analysis_id':identifier})
                for fmt in ['markdown','html']:
                    report=await call('get_analysis',{'analysis_id':identifier,'format':fmt})
                    assert report[fmt] and '2%' in report[fmt]
                markets=snapshot['investor_evidence']['markets']
                assert markets['usable_count']==0
                rows=await call('get_analysis',{'analysis_id':identifier,'section':'investor_details.market_tickers.rows'})
                row=rows['value'][0]
                assert row['raw']['cost_to_move_down_usd']=='1e100000'
                assert row['normalized']['cost_to_move_down_usd'] is None
                assert 'missing_or_invalid_depth_or_spread' in row['excluded_reasons']
                return identifier
    identifier=asyncio.run(run())
    asyncio.run(run(identifier))
