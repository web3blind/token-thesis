"""Synthetic native recovery contract; no private user corpus or network."""
import asyncio
import copy
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from token_thesis.server import MCP_RESPONSE_CHAR_BUDGET, analysis_section, compact_response
from mcp.types import CallToolResult, TextContent
from pydantic_core import to_json
from token_thesis.store import Store
from test_mcp import unpack
from test_service import MINT, research


def test_stdio_restart_diagnostics_and_follow_exact_budget_hint(tmp_path):
    r = research(tmp_path)
    initial = r.analyze(MINT, fetch_sources=False)
    saved = r.save_thesis(initial['id'], 'Synthetic reasoning ' * 600, ['token'])
    previous = copy.deepcopy(saved)
    previous['previous_assessment'] = previous.pop('assessment')
    previous['assessment_review'] = 'requires_agent_review'
    # Worst practical nested old/new market shape, with escaping-heavy content.
    markets = [{'value': {'venue': '\\"😀' * 160, 'spread': '6.2', 'sell_depth': '0'},
                'usable': True} for _ in range(100)]
    previous['comparison'] = {'evidence': {'investor': {'markets': {'old': markets, 'new': markets}}}}
    previous = r.store.save(previous)
    original = copy.deepcopy(previous)
    oversized = copy.deepcopy(previous)
    oversized['metadata'] = {'description': '\\"😀' * 50000}
    oversized = r.store.save(oversized)

    async def run():
        params = StdioServerParameters(command=sys.executable,
            args=[str(Path(__file__).with_name('fixture_mcp.py')), str(tmp_path)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                async def call(args, name='get_analysis'):
                    response = await session.call_tool(name, args)
                    assert len(response.model_dump_json()) <= MCP_RESPONSE_CHAR_BUDGET
                    return unpack(response)
                root_error = await call({'analysis_id': oversized['id']})
                assert root_error['code'] == 'response_budget_exceeded'
                root_manifest = await call(root_error['suggested_request'])
                assert root_manifest['view'] == 'manifest' and len(root_manifest['entries']) <= 5
                for identifier, section in [(saved['id'], 'assessment'), (previous['id'], 'previous_assessment')]:
                    result = await call({'analysis_id': identifier, 'section': section, 'limit': 1000})
                    assert result['code'] == 'invalid_section_pagination'
                    assert result['field'] == 'limit'
                    assert result['expected_bounds'] == {'minimum': 1, 'maximum': 50}
                    assert result['value_kind'] == 'object'
                    recovered = await call(result['suggested_request'])
                    assert recovered['section'] == section and 'text' in recovered['value']
                    manifest = await call({'analysis_id': identifier})
                    advertised = manifest[section]['read_section']
                    assert (await call({'analysis_id': identifier, 'section': advertised}))['value']['text'] == saved['assessment']['text']
                coverage = {question: {'status': 'partial', 'notes': 'Synthetic availability only.',
                    'evidence_refs': ['token'] * 19} for question in ('necessity_demand', 'value_flow_rights',
                    'supply_valuation', 'allocation_vesting_unlocks', 'liquidity', 'control_governance')}
                bad = await call({'analysis_id': saved['id'], 'coverage': coverage,
                    'attributed_to': 'Synthetic reviewer'}, 'set_coverage')
                assert bad['code'] == 'invalid_coverage_evidence_refs'
                assert bad['field'] == 'coverage.necessity_demand.evidence_refs'
                assert bad['expected_bounds'] == {'minimum': 0, 'maximum': 12}
                for section in ('comparison', 'comparison.evidence', 'comparison.evidence.investor'):
                    blocked = await call({'analysis_id': previous['id'], 'section': section, 'limit': 1})
                    assert blocked['code'] == 'response_budget_exceeded'
                    # No guessed path: follow exactly the returned machine request.
                    result = await call(blocked['suggested_request'])
                    assert result['view'] == 'manifest' and result['entries']
                    # Navigate manifests until the actual small leaf page is reachable.
                    while result['entries'][0]['value_kind'] == 'object':
                        result = await call(result['entries'][0]['suggested_request'])
                    entry = result['entries'][0]
                    assert entry['value_kind'] == 'array' and entry['total'] == 100
                    leaf = await call(entry['suggested_request'])
                    assert leaf['total'] == 100 and leaf['value'] == markets[:1]
                unsafe = await call({'analysis_id': saved['id'], 'section': '../secret.env'})
                assert unsafe['code'] == 'invalid_section_path'
                assert '../secret.env' not in str(unsafe)
    asyncio.run(run())
    asyncio.run(run())  # second real server process, immutable persisted state
    assert Store(tmp_path).load(previous['id']) == original


def test_manifest_maximum_page_is_small_with_long_or_escape_heavy_keys(tmp_path):
    for key in ('a' * 240, '\\"😀' * 160):
        snapshot = {'id': 'a' * 32, **{key + str(i): {'unread_fact': 'NEVER_RENDER_PAYLOAD' * 10000}
                                     for i in range(65)}}
        page = analysis_section(snapshot, None, start=1, limit=50, view='manifest')
        assert len(page['entries']) == 50 and page['total'] == 66 and page['next_start'] == 51
        wire = CallToolResult(content=[TextContent(type='text', text=to_json(page, indent=2).decode())],
                              structuredContent=page)
        assert len(wire.model_dump_json()) <= MCP_RESPONSE_CHAR_BUDGET
        assert compact_response(page, tmp_path) == page
        assert 'NEVER_RENDER_PAYLOAD' not in str(page)
        tail = analysis_section(snapshot, None, start=page['next_start'], limit=50, view='manifest')
        assert len(tail['entries']) == 15 and tail['next_start'] is None
