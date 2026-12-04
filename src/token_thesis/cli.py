import argparse
from decimal import Decimal
import json
from pathlib import Path
import sys
from importlib.resources import files
from .client import APIError
from .core import validate_conditions
from .store import Store
from .service import ConfigurationError, Research
from .report import render, html_report


def json_out(d):
    print(json.dumps(d, ensure_ascii=False, indent=2, allow_nan=False))


def bounded_json_file(path):
    with Path(path).open('rb') as f:
        raw = f.read(200001)
    if len(raw) > 200000:
        raise ValueError('JSON input file exceeds 200000 bytes.')
    return json.loads(raw)


def main():
    p = argparse.ArgumentParser(description='Read-only CoinGecko Solana token research. Never pass an API key on the command line.')
    p.add_argument('--env-file', default='.env', help='Local secret file; environment takes precedence.')
    p.add_argument('--state-dir', default='state')
    sp = p.add_subparsers(dest='command', required=True)
    sp.add_parser('ping')
    sp.add_parser('skill', help='Print the packaged economic-analysis workflow; no API key or state needed.')
    r = sp.add_parser('resolve'); r.add_argument('query')
    a = sp.add_parser('analyze'); a.add_argument('mint'); a.add_argument('--conditions', default='[]', help='JSON list of metric/op/value rules')
    a.add_argument('--source', action='append', default=[]); a.add_argument('--no-web', action='store_true')
    c = sp.add_parser('recheck'); c.add_argument('id'); c.add_argument('--no-web', action='store_true')
    n = sp.add_parser('save-thesis'); n.add_argument('id'); n.add_argument('text_file'); n.add_argument('--ref', action='append', default=[]); n.add_argument('--refs-file', help='JSON array of provider IDs or exact chunk citation objects')
    e = sp.add_parser('append-sources'); e.add_argument('id'); e.add_argument('--source', action='append', required=True)
    b = sp.add_parser('begin-research-pass', help='Explicit separately scoped, auditable research budget; does not refresh market data.')
    b.add_argument('id'); b.add_argument('--purpose', required=True)
    q = sp.add_parser('set-coverage'); q.add_argument('id'); q.add_argument('coverage_file'); q.add_argument('--attributed-to', required=True)
    h = sp.add_parser('attribute-holders', help='Offline immutable agent-attribution revision; exact document citations required for confirmed classifications.')
    h.add_argument('id'); h.add_argument('attributions_file', help='Bounded JSON object keyed by observed holder address')
    h.add_argument('--attributed-to', required=True)
    for name in ('read-document', 'search-document', 'discover-links'):
        d = sp.add_parser(name); d.add_argument('id'); d.add_argument('url')
        d.add_argument('--start', type=int, default=0)
        d.add_argument('--limit', type=int, default={'read-document': 4000, 'search-document': 5, 'discover-links': 20}[name])
        if name == 'search-document':
            d.add_argument('query'); d.add_argument('--context', type=int, default=200)
    l = sp.add_parser('list'); l.add_argument('--limit', type=int, default=20)
    s = sp.add_parser('show'); s.add_argument('id'); s.add_argument('--format', choices=['json', 'markdown', 'html'], default='markdown'); s.add_argument('--language', choices=['en', 'ru'], default='en')
    args = p.parse_args()
    if args.command == 'skill':
        print(files('token_thesis').joinpath('data/SKILL.md').read_text(encoding='utf-8'))
        return
    try:
        if args.command == 'analyze':
            conditions = validate_conditions(json.loads(args.conditions, parse_float=Decimal))
        store = Store(args.state_dir)
        if args.command == 'list':
            json_out(store.list(args.limit)); return
        if args.command == 'show':
            d = store.load(args.id)
            if args.format == 'json': json_out(d)
            elif args.format == 'html': print(html_report(d, args.language))
            else: print(render(d, args.language), end='')
            return
        service = Research(None, store, env_file=args.env_file)
        if args.command == 'save-thesis':
            p = Path(args.text_file)
            if p.stat().st_size > 80000:
                raise ValueError('Thesis file is too large.')
            file_refs = bounded_json_file(args.refs_file) if args.refs_file else []
            if not isinstance(file_refs, list):
                raise ValueError('References file must contain a JSON array.')
            refs = args.ref + file_refs
            json_out(service.save_thesis(args.id, p.read_text(), refs))
        elif args.command == 'append-sources': json_out(service.append_sources(args.id, args.source))
        elif args.command == 'begin-research-pass': json_out(service.begin_research_pass(args.id, args.purpose))
        elif args.command == 'attribute-holders':
            attributions = bounded_json_file(args.attributions_file)
            if not isinstance(attributions, dict):
                raise ValueError('Attributions file must contain a JSON object.')
            json_out(service.attribute_holders(args.id, attributions, args.attributed_to))
        elif args.command == 'set-coverage': json_out(service.set_coverage(args.id, bounded_json_file(args.coverage_file), args.attributed_to))
        elif args.command == 'read-document': json_out(service.read_document(args.id, args.url, args.start, args.limit))
        elif args.command == 'search-document': json_out(service.search_document(args.id, args.url, args.query, args.start, args.limit, args.context))
        elif args.command == 'discover-links': json_out(service.discover_links(args.id, args.url, args.start, args.limit))
        elif args.command == 'ping': json_out(service.get_client().get('/ping'))
        elif args.command == 'resolve': json_out(service.resolve(args.query))
        elif args.command == 'analyze': json_out(service.analyze(args.mint, conditions, args.source, not args.no_web))
        elif args.command == 'recheck': json_out(service.recheck(args.id, not args.no_web))
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from None
    except (APIError, ValueError, OSError):
        # Do not let a traceback expose locals, headers, response bodies or credential-file contents.
        print('Request failed. Verify inputs, API access, source availability and local state permissions. No result was fabricated.', file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
