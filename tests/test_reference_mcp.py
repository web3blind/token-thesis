"""Synthetic reference lifecycle through the actual native MCP transport."""
import asyncio
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_mcp import unpack
from test_service import MINT, OTHER
from token_thesis.server import MCP_RESPONSE_CHAR_BUDGET


def test_native_reference_save_recheck_keyless_restart(tmp_path):
    async def run(reopen=None):
        params = StdioServerParameters(command=sys.executable,
            args=[str(Path(__file__).with_name('fixture_reference_mcp.py')), str(tmp_path)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                async def call(name, args):
                    result = await session.call_tool(name, args)
                    assert len(result.model_dump_json()) <= MCP_RESPONSE_CHAR_BUDGET
                    return unpack(result)
                if reopen:
                    initial, saved, current, expected = reopen
                    focused = await call('get_analysis', {'analysis_id': current, 'section': 'explorer_evidence'})
                    assert focused['value'] == expected
                    a = await call('get_analysis', {'analysis_id': saved, 'section': 'assessment'})
                    assert a['value']['text'] == 'Synthetic reasoning; reference is not evidence.'
                    return
                assert len((await session.list_tools()).tools) == 14
                a = await call('analyze_token', {'mint': MINT, 'project_urls': [], 'fetch_sources': True})
                assert a['explorer_evidence']['mode'] == 'references_only'
                assert 'explorer_evidence' in a['response_projection']['focused_sections']
                focused = await call('get_analysis', {'analysis_id': a['id'], 'section': 'explorer_evidence'})
                e = focused['value']
                assert e['coverage']['explorer_requests'] == 0
                assert e['holder_references'][0]['references'][0]['url'].endswith(OTHER)
                denied = await session.call_tool('save_thesis', {'analysis_id': a['id'], 'thesis': 'Not evidence', 'evidence_refs': ['explorer_evidence']})
                assert 'error' in unpack(denied)
                saved = await call('save_thesis', {'analysis_id': a['id'], 'thesis': 'Synthetic reasoning; reference is not evidence.', 'evidence_refs': ['coin']})
                b = await call('recheck_analysis', {'analysis_id': saved['id'], 'fetch_sources': True})
                assert b['assessment_review'] == 'requires_agent_review'
                prior = await call('get_analysis', {'analysis_id': b['analysis']['id'], 'section': 'previous_assessment'})
                assert prior['value']['text'] == 'Synthetic reasoning; reference is not evidence.'
                current = await call('get_analysis', {'analysis_id': b['analysis']['id'], 'section': 'explorer_evidence'})
                assert current['value'] == e
                return a['id'], saved['id'], b['analysis']['id'], e
    ids = asyncio.run(run())
    asyncio.run(run(ids))
