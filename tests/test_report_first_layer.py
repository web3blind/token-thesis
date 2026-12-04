"""Readable economic state comes before the dossier; no new financial judgment."""
import copy
import pytest
from token_thesis.report import render, html_report, inert
from test_service import MINT, research


@pytest.mark.parametrize('language', ['en', 'ru'])
@pytest.mark.parametrize('stage', ['initial', 'saved', 'recheck'])
def test_first_layer_has_interpretation_freshness_and_gaps_before_metrics(tmp_path, language, stage):
    r = research(tmp_path)
    s = r.analyze(MINT, fetch_sources=False)
    thesis = 'Synthetic conclusion: future schedule unknown. <script>alert(1)</script>'
    if stage != 'initial':
        s = r.save_thesis(s['id'], thesis, ['token'])
    if stage == 'recheck':
        s = r.recheck(s['id'], fetch_sources=False)['analysis']
    original = copy.deepcopy(s)
    text = render(s, language)
    market = '## Рыночные факты и предложение' if language == 'ru' else '## Market evidence and supply'
    first = text[:text.index(market)]
    assert ('## Экономическое исследование: статус и актуальность' if language == 'ru'
            else '## Economic research: status and currency') in first
    assert ('## Существенные нерешённые вопросы' if language == 'ru'
            else '## Material unresolved questions') in first
    assert 'incomplete' in first
    assert ('Будущие выпуски и вестинг' if language == 'ru' else 'Allocation, vesting and future unlocks') in first
    assert ('не проверенная полнота' if language == 'ru' else 'not verified completeness') in first
    assert inert(s['market_observed_at']) in first
    if stage == 'initial':
        assert ('Текущего заключения нет' if language == 'ru' else 'No current assessment') in first
    else:
        assert inert(thesis) in first and text.count(inert(thesis)) == 1
    if stage == 'saved':
        assert ('Сохранённое заключение агента' if language == 'ru' else 'Saved agent assessment') in first
    if stage == 'recheck':
        assert ('Прежние выводы — требуется пересмотр' if language == 'ru' else 'Previous reasoning — review required') in first
        assert ('не подтверждает новое наблюдение' if language == 'ru' else 'does not confirm a new observation') in first
    html = html_report(s, language)
    assert '<script>' not in html and '<table' not in html
    assert 'Content-Security-Policy' in html
    if stage != 'initial':
        assert 'alert' in html
    assert s == original


def test_first_layer_retains_authored_gap_notes_and_citations_in_dossier(tmp_path):
    r = research(tmp_path)
    s = r.analyze(MINT, fetch_sources=False)
    s = r.set_coverage(s['id'], {'allocation_vesting_unlocks': {'status': 'partial',
        'notes': 'Dated vesting schedule remains unverified.', 'evidence_refs': ['token']}}, 'Synthetic reviewer')
    s = r.save_thesis(s['id'], 'A saved interpretation, not a calendar.', ['token'])
    text = render(s)
    first = text.split('## Market evidence and supply')[0]
    assert 'Dated vesting schedule remains unverified' in first
    assert 'Synthetic reviewer' in first
    assert 'token' in text and '## Sources, coverage and timestamps' in text
