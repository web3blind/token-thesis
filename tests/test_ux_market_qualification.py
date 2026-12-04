"""A data-valid wide-spread zero-depth row is never an execution endorsement."""
import asyncio
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_mcp import unpack
from test_service import MINT


def test_usable_quality_only_next_to_zero_depth_stdio_restart_reports(tmp_path):
    async def run(identifier=None):
        params = StdioServerParameters(command=sys.executable,
            args=[str(Path(__file__).with_name('fixture_ux_review.py')), str(tmp_path)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                async def call(name, args):
                    return unpack(await session.call_tool(name, args))
                if identifier is None:
                    initial = await call('analyze_token', {'mint': MINT, 'fetch_sources': False})
                    for language in ('en', 'ru'):
                        first = (await call('get_analysis', {'analysis_id': initial['id'],
                            'language': language, 'format': 'markdown'}))['markdown']
                        assert ('Текущего заключения нет' if language == 'ru' else 'No current assessment') in first
                    saved = await call('save_thesis', {'analysis_id': initial['id'],
                        'thesis': 'Synthetic economic interpretation: future vesting remains unknown; zero depth is not a sale guarantee.',
                        'evidence_refs': ['market_tickers']})
                    for language in ('en', 'ru'):
                        saved_report = (await call('get_analysis', {'analysis_id': saved['id'],
                            'language': language, 'format': 'markdown'}))['markdown']
                        assert ('Сохранённое заключение агента' if language == 'ru' else 'Saved agent assessment') in saved_report
                    checked = await call('recheck_analysis', {'analysis_id': saved['id'], 'fetch_sources': False})
                    assert checked['comparison']['independent_update_confirmed'] is False
                    identifier = checked['analysis']['id']
                manifest = await call('get_analysis', {'analysis_id': identifier})
                assert manifest['assessment_review'] == 'requires_agent_review'
                assert 'assessment' not in manifest
                summary = manifest['investor_evidence']['markets']
                assert summary['usable_count'] == 1
                assert summary['usable_scope'] == 'data_quality_only_not_liquidity_assessed'
                row = (await call('get_analysis', {'analysis_id': identifier,
                    'section': 'investor_details.market_tickers.rows', 'limit': 1}))['value'][0]
                assert row['usable'] is True and not row['excluded_reasons']
                assert row['usable_scope'] == 'data_quality_only_not_liquidity_assessed'
                assert row['normalized']['liquidity_adequacy'] == 'not_assessed'
                assert row['normalized']['base_sell_2pct_usd'] == '0'
                assert row['raw']['bid_ask_spread_percentage'] == '6.25'
                for language in ('en', 'ru'):
                    for format in ('markdown', 'html'):
                        report = (await call('get_analysis', {'analysis_id': identifier,
                            'language': language, 'format': format}))[format]
                        assert ('Прежние выводы — требуется пересмотр' if language == 'ru'
                                else 'Previous reasoning — review required') in report
                        assert ('не оценка достаточности ликвидности' if language == 'ru'
                                else 'not an assessment of liquidity adequacy') in report
                        assert ('Нулевая глубина не гарантирует продажу' if language == 'ru'
                                else 'Zero depth does not guarantee a sale') in report
                        assert '6.25' in report
                        market = 'Рыночные факты и предложение' if language == 'ru' else 'Market evidence and supply'
                        assert report.index('Существенные нерешённые вопросы' if language == 'ru'
                            else 'Material unresolved questions') < report.index(market)
                return identifier
    identifier = asyncio.run(run())
    asyncio.run(run(identifier))
