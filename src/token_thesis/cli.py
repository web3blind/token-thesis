import argparse
import json
from pathlib import Path
import sys
from .client import Client, APIError
from .store import Store
from .service import Research
from .report import render


def json_out(d):
    print(json.dumps(d, ensure_ascii=False, indent=2, allow_nan=False))


def main():
    p = argparse.ArgumentParser(description='Read-only CoinGecko Solana token research. Never pass an API key on the command line.')
    p.add_argument('--env-file', default='.env', help='Local secret file; environment takes precedence.')
    p.add_argument('--state-dir', default='state')
    sp = p.add_subparsers(dest='command', required=True)
    sp.add_parser('ping')
    r = sp.add_parser('resolve'); r.add_argument('query')
    a = sp.add_parser('analyze'); a.add_argument('mint'); a.add_argument('--conditions', default='[]', help='JSON list of metric/op/value rules')
    a.add_argument('--source', action='append', default=[]); a.add_argument('--no-web', action='store_true')
    c = sp.add_parser('recheck'); c.add_argument('id'); c.add_argument('--no-web', action='store_true')
    n = sp.add_parser('save-thesis'); n.add_argument('id'); n.add_argument('text_file'); n.add_argument('--ref', action='append', required=True)
    l = sp.add_parser('list'); l.add_argument('--limit', type=int, default=20)
    s = sp.add_parser('show'); s.add_argument('id'); s.add_argument('--format', choices=['json', 'markdown'], default='markdown')
    args = p.parse_args()
    try:
        store = Store(args.state_dir)
        if args.command == 'list':
            json_out(store.list(args.limit)); return
        if args.command == 'show':
            d = store.load(args.id)
            if args.format == 'json': json_out(d)
            else: print(render(d), end='')
            return
        client = Client.from_env(args.env_file)
        service = Research(client, store)
        if args.command == 'save-thesis':
            p = Path(args.text_file)
            if p.stat().st_size > 80000:
                raise ValueError('Thesis file is too large.')
            json_out(service.save_thesis(args.id, p.read_text(), args.ref))
        elif args.command == 'ping': json_out(client.get('/ping'))
        elif args.command == 'resolve': json_out(service.resolve(args.query))
        elif args.command == 'analyze': json_out(service.analyze(args.mint, json.loads(args.conditions), args.source, not args.no_web))
        elif args.command == 'recheck': json_out(service.recheck(args.id, not args.no_web))
    except (APIError, ValueError, OSError):
        # Do not let a traceback expose locals, headers, response bodies or credential-file contents.
        print('Request failed. Verify inputs, API access, source availability and local state permissions. No result was fabricated.', file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
