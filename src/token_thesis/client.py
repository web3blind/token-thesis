"""Fixed-origin CoinGecko Pro REST client. Never propagates provider error bodies."""
import json
from http.client import HTTPException
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import build_opener, Request, HTTPRedirectHandler

BASE = 'https://pro-api.coingecko.com/api/v3'
MAX_BYTES = 4_000_000


class APIError(RuntimeError):
    def __init__(self, status=None):
        self.status = status
        super().__init__('CoinGecko request failed' + (f' (HTTP {status})' if status else ' (network or response error)'))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, key, *, opener=None, sleep=time.sleep):
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,200}', key):
            raise ValueError('Missing or invalid COINGECKO_API_KEY. Configure the environment or an explicit env file.')
        self._key = key
        self.opener = opener or build_opener(NoRedirect())
        self.sleep = sleep

    @classmethod
    def from_env(cls, env_file=None):
        key = os.environ.get('COINGECKO_API_KEY')
        if not key and env_file:
            p = Path(env_file)
            if p.exists():
                for line in p.read_text().splitlines():
                    if line.startswith('COINGECKO_API_KEY='):
                        key = line.split('=', 1)[1].strip().strip('"\'')
        return cls(key)

    def get(self, path, params=None):
        if not isinstance(path, str) or not re.fullmatch(r'/[A-Za-z0-9_/,.-]+', path) or '..' in path or path.startswith('//'):
            raise ValueError('Invalid CoinGecko API path.')
        url = BASE + path + ('?' + urlencode(params) if params else '')
        req = Request(url, headers={'x-cg-pro-api-key': self._key, 'Accept': 'application/json', 'User-Agent': 'TokenThesis/0.1'})
        for attempt in range(3):
            try:
                with self.opener.open(req, timeout=20) as r:
                    payload = r.read(MAX_BYTES + 1)
                    if len(payload) > MAX_BYTES:
                        raise APIError()
                    data = json.loads(payload, parse_float=str)
                    if not isinstance(data, dict):
                        raise APIError()
                    return data
            except HTTPError as e:
                status = e.code
                e.close()
                if attempt < 2 and (status == 429 or status in (500, 502, 503, 504)):
                    raw = (e.headers or {}).get('Retry-After', '')
                    delay = min(10, int(raw)) if str(raw).isdigit() else 2 ** attempt
                    self.sleep(delay)
                    continue
                raise APIError(status) from None
            except (HTTPException, URLError, TimeoutError, OSError, ValueError):
                raise APIError() from None
        raise APIError()
