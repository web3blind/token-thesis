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
    n = sp.add_parser('save-thesis'); n.add_argument('id'); n.add_argument('text_file'); n.add_argument('--ref', action='append', required=True)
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
            json_out(service.save_thesis(args.id, p.read_text(), args.ref))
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
