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
             '', '## ' + t('Market evidence and supply', 'Рыночные факты и предложение')]
    for key, m in s['metrics'].items():
        title = LABELS.get(key, (key, key))[1 if ru else 0]
        lines.append(f'- {inert(title)}: **{display(m["value"])} {inert(m["unit"])}**. {link(m["source"], sources[m["source"]]["endpoint"])}.')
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
    lines += ['', '## ' + t('Holders and history', 'Держатели и история'),
              f'{t("Daily candles", "Дневных свечей")}: {s["history"]["candle_count"]}. UTC Unix: {s["history"]["first_unix"]} — {s["history"]["last_unix"]}.',
              inert(s['history']['caution']), inert(s['holders']['caution']), '',
              '## ' + t('Project sources actually read', 'Прочитанные источники проекта')]
    for d in s['documents']:
        url = d.get('url', d['requested_url'])
        lines.append(f'- {link(url, url)}: **{inert(d["status"])}**.')
        if d.get('text'):
            lines.append(t('Untrusted source excerpt: ', 'Недоверенный фрагмент источника: ') + inert(d['text'][:2500]))
            if d.get('text_truncated'):
                lines.append(t('Partial reading: excerpt truncated; full fetched-text hash retained.', 'Частичное чтение: текст сокращён, хеш полученного полного текста сохранён.'))
        else: lines.append(inert(d.get('error', 'No readable text.')))
    lines += ['', '## ' + t('User-defined conditions', 'Пользовательские условия')]
    for c in s['condition_results']:
        lines.append(f'- {inert(c["metric"])} {inert(c["op"])} {display(c["value"])}: **{c["status"]}**; observed {display(c["observed"])}; freshness: {inert(c.get("observation_freshness", "unknown"))}.')
    if not s['condition_results']: lines.append(t('No thresholds specified. No purchase authorization.', 'Пороги не заданы. Разрешение на покупку не выдавалось.'))
    if s.get('comparison'): lines += ['', render_delta(s, language)]
    assessment = s.get('assessment') or s.get('previous_assessment')
    if assessment:
        lines += ['', '## ' + (t('Previous reasoning — review required', 'Прежние выводы — требуется пересмотр') if not s.get('assessment') else t('Saved agent assessment', 'Сохранённое заключение агента')),
                  '\n\n'.join(inert(line) for line in assessment['text'].splitlines() if line.strip()), t('Agent interpretation, not a provider fact. References: ', 'Интерпретация агента, не факт провайдера. Источники: ') + ', '.join(inert(x) for x in assessment['evidence_refs'])]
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
    lines += ['Independent upstream update confirmed: **' + str(c.get('independent_update_confirmed', False)).lower() + '**.',
              'Cached, repeated or regressed timestamps do not confirm a new observation. Saved reasoning requires agent review; no trade authorization.']
    return '\n'.join(lines)


def html_report(snapshot, language='en'):
    rendered = MarkdownIt('commonmark', {'html': False}).render(render(snapshot, language))
    chunks = [rendered]
    return '<!doctype html><html lang="' + language + '"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src \'none\'; base-uri \'none\'"><title>Token Thesis — ' + escape(str(snapshot.get('symbol', 'Research'))) + '</title><style>body{margin:0;background:#f5f7fb;color:#14213a;font:18px/1.65 system-ui,sans-serif}main{max-width:980px;margin:36px auto;padding:32px;background:white;border:1px solid #d5deeb;border-radius:16px}header{font-weight:750;color:#176856;letter-spacing:.04em}h1{font-size:38px;line-height:1.2}h2{font-size:25px;border-top:1px solid #d5deeb;padding-top:24px;margin-top:32px}p,li,code{overflow-wrap:anywhere}p{white-space:pre-wrap}a{color:#145c9d}a:focus-visible{outline:3px solid #176856;outline-offset:3px}code{font-size:.87em}footer{margin-top:32px;color:#42546b}@media(max-width:600px){main{margin:8px;padding:18px}body{font-size:16px}}</style><main><header>TOKEN THESIS · SOLANA RESEARCH</header>' + ''.join(chunks) + '<footer>Market and onchain data powered by CoinGecko. Read-only research; not investment advice.</footer></main></html>'
