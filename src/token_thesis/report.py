"""Readable bilingual reports; provider/source text is inert in Markdown and HTML."""
from decimal import Decimal
from html import escape
import re
from markdown_it import MarkdownIt
from urllib.parse import quote

LABELS = {
 'price_usd': ('Token price', 'Цена токена'),
 'market_cap_usd': ('Provider market cap', 'Капитализация по token endpoint'),
 'fdv_usd': ('Provider FDV', 'FDV по token endpoint'),
 'token_reserve_usd': ('Token-side reserves', 'Резервы только токена'),
 'volume_24h_usd': ('Token volume, 24h', 'Объём токена, 24ч'),
 'sampled_pool_tvl_usd': ('Sampled two-sided pool TVL', 'Двухсторонний TVL выборки пулов'),
 'top_pool_reserve_usd': ('Largest sampled pool TVL', 'TVL крупнейшего пула выборки'),
 'solana_total_supply': ('Solana mint supply', 'Предложение Solana mint'),
 'global_circulating_supply': ('Circulating supply, all platforms', 'Circulating supply, все платформы'),
 'global_total_supply': ('Total supply, all platforms', 'Total supply, все платформы'),
 'global_max_supply': ('Max supply, all platforms', 'Max supply, все платформы'),
 'holders_count': ('Holder addresses', 'Адресов-держателей'),
 'top10_holders_pct': ('Top-10 / total supply', 'Top-10 / total supply')}


def display(value):
    if value is None:
        return 'unavailable'
    try:
        n = Decimal(str(value))
        if not n.is_finite(): return 'unavailable'
        if n == 0: return '0'
        return format(n, ',.2f').rstrip('0').rstrip('.') if abs(n) >= 1 else format(n, '.8g')
    except (ValueError, ArithmeticError):
        return 'unavailable'


def inert(value):
    text = re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', str(value if value is not None else ''))
    text = text.encode('utf-8', errors='replace').decode('utf-8')
    return re.sub(r'([\\`*_{}\[\]()#+.!|<>~-])', r'\\\1', text)


def link(text, url):
    if not isinstance(url, str) or not url.startswith('https://'):
        return inert(text)
    return '[' + inert(text) + '](' + quote(url, safe=':/?=&%#@') + ')'


def citation_label(ref):
    if isinstance(ref, str):
        return ref
    return (str(ref.get('requested_url')) + ' [' + str(ref.get('start')) + ',' + str(ref.get('end'))
            + ') document SHA256=' + str(ref.get('content_sha256')) + ' chunk SHA256='
            + str(ref.get('chunk_sha256')) + ' snapshot=' + str(ref.get('analysis_id')))


def investor_report(snapshot, language='en'):
    evidence = snapshot.get('investor_evidence')
    if not evidence:
        return []
    ru = language == 'ru'
    lines = ['', '## ' + ('Инвесторские данные API' if ru else 'Investor API evidence')]
    h = evidence.get('holders_history', {})
    holder_warning = ('Beta: это адреса, не люди и не доказательство принятия продукта. Запрошено 30 дней; пропуски и короткий диапазон не дают полного месячного тренда.'
                      if ru else h.get('warning'))
    lines.append('- ' + ('История адресов' if ru else 'Holder address history') + ': '
                 + inert(h.get('status')) + '; ' + inert(h.get('first_at')) + ' → ' + inert(h.get('last_at'))
                 + '; ' + display(h.get('first_count')) + ' → ' + display(h.get('last_count'))
                 + '; Δ ' + display(h.get('change_addresses')) + ' (' + display(h.get('change_percent'))
                 + '%); gaps: ' + display(h.get('gap_count')) + '. ' + inert(holder_warning))
    markets = evidence.get('markets', {})
    market_warning = ('Только первая страница, до 100 рынков. Глубина ±2% — данные провайдера, не гарантированная цена сделки; суммы площадок не складываются. Для quote-позиции это глубина другого базового актива, не продажи изучаемого токена. Флаги и trust не доказывают отсутствие накруток.'
                      if ru else markets.get('warning', markets.get('reason')))
    qualification = ('usable — только проверки данных, идентичности и флагов, не оценка достаточности ликвидности. Высокий spread и нулевая depth могут сохранять usable=true. Нулевая глубина не гарантирует продажу.'
                     if ru else 'Usable means data, identity and flag checks only, not an assessment of liquidity adequacy. High spread and zero depth can remain usable data. Zero depth does not guarantee a sale.')
    lines.append('- ' + ('Рынки' if ru else 'Markets') + ': ' + inert(markets.get('status')) + '. ' + inert(market_warning)
                 + ' ' + inert(qualification))
    for market in markets.get('ranked_markets', []):
        lines.append('- ' + inert(market['market'].get('name')) + ' ' + inert(market.get('base')) + '/' + inert(market.get('target'))
                     + '; asset side: ' + inert(market.get('asset_side')) + '; spread: ' + display(market.get('bid_ask_spread_percentage'))
                     + '%; 2% base price up/down USD: ' + display(market.get('cost_to_move_up_usd')) + ' / '
                     + display(market.get('cost_to_move_down_usd')) + '; trust: ' + inert(market.get('trust_score') or 'unknown'))
    supply = evidence.get('supply_diagnostics', {})
    supply_warning = ('anomaly=true: ненадёжное обновление баланса; CoinGecko использует последний надёжный баланс до проверки. Неизвестный флаг не означает отсутствие аномалии. Глобальное предложение не равно выпуску Solana. Балансы и метки не подтверждают команду, стейкинг, вестинг или разблокировки.'
                      if ru else supply.get('warning'))
    lines.append('- ' + ('Предложение: аномальных кошельков ' if ru else 'Supply: anomalous wallets ')
                 + display(supply.get('anomalous_wallet_count')) + '; unknown flags: ' + display(supply.get('unknown_anomaly_flag_count'))
                 + '; non-circulating/outstanding: ' + display(supply.get('non_circulating_supply')) + ' / ' + display(supply.get('outstanding_supply'))
                 + '; supply updated: ' + inert(supply.get('supply_updated_at')) + '. ' + inert(supply_warning))
    lines.append('- ' + ('Будущие разблокировки: API не подтверждён. ' if ru else 'Future unlock API gap: ')
                 + inert(evidence.get('future_unlocks', {}).get('reason')))
    return lines


def risk_report(snapshot, language='en'):
    ru = language == 'ru'
    t = lambda en, russian: russian if ru else en
    bounded = lambda value: inert(str(value)[:500])
    controls = snapshot.get('mint_controls', {})
    lines = ['', '## ' + t('Mint controls and concentration risks', 'Риски управления mint и концентрации'),
             t('Parsed onchain facts are separate from project claims and agent holder attributions. Absence of one control is not risk-free.',
               'Разобранные onchain-факты отделены от заявлений проекта и атрибуции агента. Отсутствие одного полномочия не означает отсутствие риска.'),
             '- Solana controls: **' + bounded(controls.get('status', 'not_checked')) + '**.']
    if controls.get('status') == 'ok':
        c = controls.get('controls', {})
        lines += ['- Mint: ' + bounded(controls.get('mint')) + '; program: ' + bounded(controls.get('program')) + '.',
                  '- Mint authority: ' + bounded(c.get('mint_authority', 'unavailable'))
                  + '; freeze authority: ' + bounded(c.get('freeze_authority', 'unavailable'))
                  + '. ' + t('None = verified absent at the inspected slot.', 'None = подтверждённое отсутствие в проверенном слоте.')]
        fields = {
            'permanent_delegate': ('authority', 'holder_can_revoke'),
            'transfer_hook': ('authority', 'program_id', 'can_update_program'),
            'transfer_fee_config': ('config_authority', 'withdraw_authority', 'effective_fee_status'),
            'default_account_state': ('state',), 'non_transferable': (),
        }
        for name, keys in fields.items():
            item = c.get(name, {})
            lines.append('- **' + inert(name) + '**: ' + bounded(item.get('status', 'unavailable'))
                         + '; ' + '; '.join(k + ': ' + bounded(item.get(k, 'unassessed')) for k in keys) + '.')
        delegate = c.get('permanent_delegate', {})
        if delegate.get('capabilities'):
            lines.append(t('Permanent Delegate capabilities: ', 'Полномочия Permanent Delegate: ')
                         + ', '.join(bounded(v) for v in delegate['capabilities'][:10]) + '.')
        hook = c.get('transfer_hook', {})
        if hook.get('can_update_program'):
            lines.append(t('Transfer hook may currently be disabled, but retained authority can enable/update its program. This is a control risk, not a safety verdict.',
                           'Transfer hook может быть отключён сейчас, но сохранённая authority может включить/заменить программу. Это риск управления, не признак безопасности.'))
        fee = c.get('transfer_fee_config', {})
        for key in ('older_fee', 'newer_fee'):
            if isinstance(fee.get(key), dict):
                lines.append('- ' + key + ': ' + '; '.join(k + ': ' + bounded(fee[key].get(k))
                             for k in ('epoch', 'basis_points', 'maximum_fee_raw')) + '.')
        unknown = c.get('unassessed_extensions', [])
        lines.append(t('Unknown/unassessed extension types: ', 'Неоценённые типы расширений: ')
                     + (', '.join(bounded(item.get('type')) for item in unknown[:128]) if unknown else t('none in inspected layout', 'нет в проверенной структуре')) + '.')
    else:
        lines.append(t('Controls unavailable/not checked is not verified absence: ', 'Недоступность/отсутствие проверки не подтверждает отсутствие полномочий: ')
                     + bounded(controls.get('reason', 'not_checked')))
    p = controls.get('provenance', {})
    lines.append('- RPC: ' + bounded(p.get('rpc')) + '; slot: ' + bounded(p.get('slot'))
                 + '; genesis: ' + bounded(p.get('genesis_hash')) + '; commitment: ' + bounded(p.get('commitment'))
                 + '; retrieved: ' + bounded(p.get('retrieved_at')) + '; account SHA256: ' + bounded(p.get('account_sha256')) + '.')
    lines += ['- ' + bounded(x) for x in controls.get('limitations', [])[:15]]
    lines += ['', '### ' + t('Observed holders — not the complete distribution', 'Наблюдаемые держатели — не полное распределение'),
              t('Raw provider concentration remains in market evidence above; its percentages/labels are not reclassified onchain facts.',
                'Исходная концентрация провайдера остаётся в рыночных фактах выше; его проценты/метки не являются проверенной onchain-атрибуцией.')]
    h = snapshot.get('holder_concentration', {})
    if h.get('status') != 'sample_only':
        lines.append(t('Adjusted sample unavailable: ', 'Скорректированная выборка недоступна: ') + bounded(h.get('reason', 'not_checked')))
        return lines
    lines.append(t('Denominator = TOTAL Solana mint supply, not filtered holders: ', 'Знаменатель = ПОЛНОЕ предложение Solana mint, не отфильтрованные держатели: ')
                 + bounded(h.get('total_supply_raw')) + ' raw units; decimals: ' + bounded(h.get('decimals')) + '.')
    lines.append('Sample count: ' + bounded(h.get('sample_count')) + '; excluded confirmed staking positions: '
                 + bounded(h.get('excluded_staking_count')) + '; excluded raw balance: ' + bounded(h.get('excluded_staking_raw')) + '.')
    for key, value in h.get('metrics', {}).items():
        lines.append('- ' + inert(key) + ': ' + display(value) + '%.')
    lines.append(t('Unknown attribution addresses retained in adjusted risk view: ', 'Неизвестные адреса сохранены в скорректированной оценке риска: ')
                 + ', '.join(bounded(v) for v in h.get('unknown_attribution_addresses', [])[:100]) + '.')
    for address, entry in list(snapshot.get('holder_attributions', {}).items())[:100]:
        lines.append('- ' + bounded(address) + ': ' + bounded(entry.get('category')) + '; confirmed by agent: '
                     + bounded(entry.get('confirmed')) + '; author: ' + bounded(entry.get('attributed_to'))
                     + '; agent_attribution_not_verified_truth. ' + bounded(entry.get('notes')))
        for ref in entry.get('evidence_refs', [])[:3]:
            lines.append('  - Attribution citation (not automatic truth): ' + bounded(citation_label(ref)))
    for lead in h.get('provider_labels', [])[:100]:
        lines.append('- Unverified provider label: ' + bounded(lead.get('address')) + ': ' + bounded(lead.get('label')) + '.')
    timing = h.get('timing', {})
    lines.append('Holder upstream: ' + bounded(timing.get('holders_upstream_at')) + '; retrieved: '
                 + bounded(timing.get('holders_retrieved_at')) + '; supply retrieved: ' + bounded(timing.get('supply_retrieved_at'))
                 + '; RPC slot: ' + bounded(timing.get('rpc_slot')) + '. ' + bounded(timing.get('warning')))
    lines += ['- ' + bounded(x) for x in h.get('limitations', [])[:15]]
    return lines


QUESTION_TITLES = {
    'necessity_demand': ('Token necessity and demand', 'Необходимость токена и спрос'),
    'value_flow_rights': ('Value flow and holder rights', 'Потоки стоимости и права держателя'),
    'supply_valuation': ('Supply and valuation', 'Предложение и оценка'),
    'allocation_vesting_unlocks': ('Allocation, vesting and future unlocks', 'Будущие выпуски и вестинг'),
    'liquidity': ('Liquidity and execution uncertainty', 'Ликвидность и неопределённость исполнения'),
    'control_governance': ('Control and governance', 'Контроль и управление')}


def research_first_layer(s, language):
    ru = language == 'ru'
    t = lambda en, russian: russian if ru else en
    state = s.get('research_status', {})
    lines = ['', '## ' + t('Economic research: status and currency', 'Экономическое исследование: статус и актуальность'),
        '- ' + t('Declared research status', 'Заявленный статус исследования') + ': **' + inert(state.get('status', 'not_assessed')) + '**. '
        + t('Agent-attributed scope, not verified completeness or investment approval.', 'Охват по оценке агента, не проверенная полнота и не инвестиционное одобрение.'),
        '- ' + t('Market facts observed at', 'Время наблюдения рыночных фактов') + ': ' + inert(s.get('market_observed_at', s['created_at']))
        + '; ' + t('evidence revision', 'редакция доказательств') + ': ' + inert(s['created_at']) + '.']
    comparison = s.get('comparison')
    if comparison:
        lines.append('- ' + t('Recheck against', 'Повторная проверка относительно') + ': ' + inert(comparison.get('baseline_id'))
            + '; ' + t('independent upstream update confirmed', 'независимое обновление источника подтверждено') + ': '
            + str(comparison.get('independent_update_confirmed', False)).lower() + '. '
            + t('Cached, repeated or unknown freshness does not confirm a new observation. Recheck does not renew the saved interpretation.',
                'Кэшированная, повторная или неизвестная свежесть не подтверждает новое наблюдение. Повторная проверка не обновляет сохранённый вывод.'))
    unavailable = [x['id'] for x in s.get('sources', []) if x.get('status') not in ('ok', 'available')]
    if unavailable:
        lines.append('- ' + t('Partial/unavailable provider observations (not economic coverage)', 'Частичные/недоступные наблюдения провайдера (не экономический охват)')
                     + ': ' + ', '.join(inert(x) for x in unavailable) + '.')
    assessment = s.get('assessment') or s.get('previous_assessment')
    if not s.get('assessment'):
        lines.append(t('No current assessment. Evidence collection is not a completed economic interpretation.',
                       'Текущего заключения нет. Сбор данных не является завершённой экономической интерпретацией.'))
    assessment_lines = []
    if assessment:
        lines.append(t('Saved agent interpretation follows the unresolved questions below; it is not automatically reapproved.',
                       'Сохранённая интерпретация агента приведена после нерешённых вопросов ниже; она не одобряется автоматически.'))
        assessment_lines = ['', '## ' + (t('Saved agent assessment', 'Сохранённое заключение агента') if s.get('assessment')
            else t('Previous reasoning — review required', 'Прежние выводы — требуется пересмотр')),
            t('Authored at: ', 'Дата заключения: ') + inert(assessment.get('authored_at', assessment.get('saved_at', 'unknown')))
            + '; ' + t('review status: ', 'статус пересмотра: ') + inert(s.get('assessment_review', 'not_recorded')) + '.',
            '\n\n'.join(inert(line) for line in assessment['text'].splitlines() if line.strip()),
            t('Agent interpretation, not a provider fact. References: ', 'Интерпретация агента, не факт провайдера. Источники: ')
            + ', '.join(inert(citation_label(x)) for x in assessment['evidence_refs'])]
    lines += ['', '## ' + t('Material unresolved questions', 'Существенные нерешённые вопросы')]
    ledger = s.get('question_coverage', {})
    gaps = [(q, e) for q, e in ledger.items() if e.get('status') not in ('supported', 'not_applicable') or e.get('review_required')]
    for question, entry in gaps:
        title = QUESTION_TITLES.get(question, (question, question))[1 if ru else 0]
        lines.append('- **' + inert(title) + '**: ' + inert(entry.get('status'))
            + '; ' + t('review required', 'требует пересмотра') + ': ' + str(bool(entry.get('review_required'))).lower()
            + '; ' + t('agent', 'агент') + ': ' + inert(entry.get('attributed_to')) + '. ' + inert(entry.get('notes')))
    if not gaps:
        lines.append(t('No unresolved entries recorded in the host ledger; this is not proof of no risks.' if ledger else 'Economic question ledger not assessed; no completeness claim.',
                       'В журнале агента не записаны нерешённые вопросы; это не доказательство отсутствия рисков.' if ledger else 'Экономические вопросы не оценены; полнота не установлена.'))
    if state.get('deferred_urls'):
        lines.append(t('Deferred, not read: ', 'Отложено, не прочитано: ') + ', '.join(inert(x) for x in state['deferred_urls']))
    if state.get('budget_exhausted'):
        lines.append(t('Research budget exhausted; unresolved scope remains.', 'Бюджет исследования исчерпан; нерешённые вопросы сохраняются.'))
    return lines + assessment_lines


def render(s, language='en'):
    if language not in ('en', 'ru'): raise ValueError('language must be en or ru')
    ru = language == 'ru'
    t = lambda en, russian: russian if ru else en
    sources = {x['id']: x for x in s['sources']}
    lines = [f'# {inert(s.get("name"))} ({inert(s.get("symbol"))})', '',
             f'Solana mint: `{s["mint"]}`', f'{t("Snapshot", "Снимок")}: `{s["id"]}`',
             f'{t("Retrieved", "Получено")}: {inert(s["created_at"])}', '',
             '> ' + t('Read-only research. Evidence, project claims and agent interpretations differ. No trade approval.',
                      'Исследование без сделок. Факты, заявления проекта и выводы агента различаются. Это не разрешение на покупку.'),
             ]
    lines += research_first_layer(s, language)
    lines += ['', '## ' + t('Market evidence and supply', 'Рыночные факты и предложение')]
    for key, m in s['metrics'].items():
        title = LABELS.get(key, (key, key))[1 if ru else 0]
        lines.append(f'- {inert(title)}: **{display(m["value"])} {inert(m["unit"])}**. {link(m["source"], sources[m["source"]]["endpoint"])}.')
    lines += investor_report(s, language)
    lines += risk_report(s, language)
    from .explorer_evidence import explorer_report
    lines += explorer_report(s, language, inert, link)
    lines += ['', '## ' + t('Liquidity and pool coverage', 'Ликвидность и охват пулов'),
              t('First-page sample only. Token-side reserves differ from two-sided TVL; neither measures executable order depth.',
                'Только первая страница пулов. Резервы токена и двухсторонний TVL не показывают глубину конкретной продажи.')]
    for p in s['pools'][:5]:
        lines.append(f'- {inert(p.get("name") or p["address"])}: TVL {display(p["reserve_usd"])} USD; 24h {display(p["volume_24h_usd"])} USD. `{inert(p["address"])}`')
    lines += ['', '## ' + t('Tokenomics: evidence still needed', 'Токеномика: недостающие доказательства')]
    titles = {'token_necessity': ('Demand and necessity', 'Спрос и необходимость'), 'allocation': ('Allocation and insiders', 'Распределение и инсайдеры'),
              'unlocks': ('Unlocks and dilution', 'Разблокировки и разводнение'), 'value_capture': ('Holder rights and value capture', 'Права держателя и стоимость'),
              'governance': ('Governance and control', 'Управление и контроль')}
    for k, c in s['coverage'].items():
        lines.append(f'- **{titles[k][1 if ru else 0]}**: {inert(c["status"])}. {inert(c["reason"])}')
    if s.get('question_coverage'):
        lines += ['', '## ' + t('Research coverage, gaps and conflicts', 'Охват исследования, пробелы и противоречия')]
        state = s.get('research_status', {})
        lines.append('Status: **' + inert(state.get('status', 'incomplete')) + '**. ' + inert(state.get('warning', '')))
        for question, entry in s['question_coverage'].items():
            lines.append('- **' + inert(question) + '**: ' + inert(entry['status'])
                         + '; review required: ' + str(bool(entry.get('review_required'))).lower()
                         + '; agent: ' + inert(entry.get('attributed_to')) + '. ' + inert(entry.get('notes')))
            for ref in entry.get('evidence_refs', []):
                lines.append('  - ' + inert(citation_label(ref)))
        budget = s.get('research_budget', {})
        lines.append('Source budget: ' + str(budget.get('attempts_used', 0)) + '/' + str(budget.get('max_attempts', 48))
                     + ' attempts; ' + str(len(budget.get('unique_urls', []))) + '/24 unique sources. '
                     + 'Exhausted: ' + str(bool(budget.get('exhausted'))).lower() + '.')
        if state.get('deferred_urls'):
            lines.append('Deferred (not read): ' + ', '.join(inert(u) for u in state['deferred_urls']))
        lines.append('Market facts observed at: ' + inert(s.get('market_observed_at', s['created_at'])) + '; evidence revision: ' + inert(s['created_at']))
    lines += ['', '## ' + t('Holders and history', 'Держатели и история'),
              f'{t("Daily candles", "Дневных свечей")}: {s["history"]["candle_count"]}. UTC Unix: {s["history"]["first_unix"]} — {s["history"]["last_unix"]}.',
              inert(s['history']['caution']), inert(s['holders']['caution']), '',
              '## ' + t('Project sources actually read', 'Прочитанные источники проекта')]
    for d in s['documents']:
        url = d.get('url', d['requested_url'])
        lines.append(f'- {link(url, url)}: **{inert(d["status"])}**.')
        if d.get('text'):
            lines.append(t('Untrusted source excerpt: ', 'Недоверенный фрагмент источника: ') + inert(d['text'][:2500]))
            lines.append('Requested: ' + inert(d.get('requested_url')) + '; retrieved: ' + inert(d.get('retrieved_at'))
                         + '; document SHA256: ' + inert(d.get('content_sha256')) + '; characters: ' + str(d.get('text_length', len(d['text']))) + '.')
            if d.get('document_ref') and d.get('full_text_available'):
                lines.append(t('Full extracted text stored immutably; displayed excerpt is NOT the full reading. Use read_document/search_document to inspect remaining sections. ',
                               'Полный извлечённый текст сохранён неизменяемо; показанный фрагмент НЕ означает прочтение документа. Остальные разделы: read_document/search_document. ')
                             + 'Preview truncated: ' + str(bool(d.get('text_truncated'))).lower() + '.')
            elif d.get('text_truncated'):
                lines.append(t('Legacy partial reading: only excerpt/hash retained; full text unavailable.', 'Прежнее частичное чтение: сохранены только фрагмент/хеш; полного текста нет.'))
            else:
                lines.append(t('Legacy saved excerpt only; full-text availability is not established.', 'Сохранён только прежний фрагмент; наличие полного текста не установлено.'))
        else: lines.append(inert(d.get('error', 'No readable text.')))
    lines += ['', '## ' + t('User-defined conditions', 'Пользовательские условия')]
    for c in s['condition_results']:
        lines.append(f'- {inert(c["metric"])} {inert(c["op"])} {display(c["value"])}: **{c["status"]}**; observed {display(c["observed"])}; freshness: {inert(c.get("observation_freshness", "unknown"))}.')
    if not s['condition_results']: lines.append(t('No thresholds specified. No purchase authorization.', 'Пороги не заданы. Разрешение на покупку не выдавалось.'))
    if s.get('comparison'): lines += ['', render_delta(s, language)]
    lines += ['', '## ' + t('Sources, coverage and timestamps', 'Источники, охват и время')]
    for x in s['sources']:
        lines.append(f'- {link(x["id"], x["endpoint"])}: {inert(x["status"])}; HTTP {x["http_status"]}. Retrieved: {inert(x["retrieved_at"])}. Upstream: {inert(x.get("upstream_at") or "unknown")}.')
    lines += ['', '## ' + t('Limitations', 'Ограничения')] + ['- ' + inert(x) for x in s['limitations']]
    lines += ['', t('Display values are rounded; JSON retains original decimals.', 'Числа в тексте округлены. Исходная точность сохранена в JSON.'), '',
              'Market and onchain data powered by [CoinGecko](https://www.coingecko.com/en/api).']
    return '\n'.join(lines) + '\n'


def render_delta(snapshot, language='en'):
    c = snapshot.get('comparison', {})
    lines = ['## ' + ('Что изменилось' if language == 'ru' else 'What changed'),
             f'Baseline observation: `{c.get("baseline_id")}`. Compared observation: `{c.get("current_id")}`. Exported revision: `{snapshot.get("id")}`.',
             'Evidence/conditions need review: **' + str(snapshot.get('needs_reassessment', True)).lower() + '**.',
             'Economic reasoning review: **' + inert(snapshot.get('assessment_review', 'not_recorded')) + '**.']
    for name, d in c.get('metrics', {}).items():
        if d['status'] == 'changed':
            lines.append(f'- {inert(name)}: {display(d["old"])} → {display(d["new"])}; delta {inert(d["percent"] or "n/a")}% ({inert(d["unit"])}). Freshness: {inert(d.get("observation_freshness", "unknown"))}.')
        elif d['status'] != 'unchanged':
            lines.append(f'- {inert(name)}: **{inert(d["status"])}**. No comparable market delta asserted.')
    for section, changes in c.get('evidence', {}).items():
        if changes: lines.append(f'- Changed evidence: **{inert(section)}** ({len(changes)} entries). Exact before/after in JSON.')
    for cond in c.get('conditions', []):
        lines.append(f'- Condition {inert(cond["metric"])}: {cond["previous_status"]} → {cond["status"]}; transition {inert(cond["comparison_status"])}; freshness {inert(cond["observation_freshness"])}.')
    controls_freshness = c.get('solana_controls_observation_freshness')
    if controls_freshness:
        lines.append('Solana control-slot freshness: **' + inert(controls_freshness.get('status'))
                     + '** (' + inert(controls_freshness.get('old_slot')) + ' → '
                     + inert(controls_freshness.get('new_slot')) + '). Not evidence of fresh market prices.')
    lines += ['Independent upstream update confirmed: **' + str(c.get('independent_update_confirmed', False)).lower() + '**.',
              'Cached, repeated or regressed timestamps do not confirm a new observation. Saved reasoning requires agent review; no trade authorization.']
    return '\n'.join(lines)


def html_report(snapshot, language='en'):
    rendered = MarkdownIt('commonmark', {'html': False}).render(render(snapshot, language))
    chunks = [rendered]
    return '<!doctype html><html lang="' + language + '"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src \'none\'; base-uri \'none\'"><title>Token Thesis — ' + escape(str(snapshot.get('symbol', 'Research'))) + '</title><style>body{margin:0;background:#f5f7fb;color:#14213a;font:18px/1.65 system-ui,sans-serif}main{max-width:980px;margin:36px auto;padding:32px;background:white;border:1px solid #d5deeb;border-radius:16px}header{font-weight:750;color:#176856;letter-spacing:.04em}h1{font-size:38px;line-height:1.2}h2{font-size:25px;border-top:1px solid #d5deeb;padding-top:24px;margin-top:32px}p,li,code{overflow-wrap:anywhere}p{white-space:pre-wrap}a{color:#145c9d}a:focus-visible{outline:3px solid #176856;outline-offset:3px}code{font-size:.87em}footer{margin-top:32px;color:#42546b}@media(max-width:600px){main{margin:8px;padding:18px}body{font-size:16px}}</style><main><header>TOKEN THESIS · SOLANA RESEARCH</header>' + ''.join(chunks) + '<footer>Market and onchain data powered by CoinGecko. Read-only research; not investment advice.</footer></main></html>'
