import io
import json
from urllib.error import HTTPError, URLError
import pytest
from token_thesis.client import Client, APIError, NoRedirect
from token_thesis.web import safe_target, extract_page

SECRET='synthetic-key-for-tests-only'

class Response(io.BytesIO):
    def __init__(self,data):super().__init__(data);self.status=200

class Opener:
    def __init__(self,results):self.results=iter(results);self.requests=[]
    def open(self,req,timeout):
        self.requests.append(req)
        r=next(self.results)
        if isinstance(r,Exception):raise r
        return Response(json.dumps(r).encode())

def http_error(code,header=None):
    return HTTPError('https://pro-api.coingecko.com/api/v3/test',code,'synthetic '+SECRET,header or {},None)

def test_api_uses_header_not_query():
    o=Opener([{'data':{}}]);c=Client(SECRET,opener=o,sleep=lambda _:None)
    c.get('/onchain/search/pools',{'query':'BONK'})
    r=o.requests[0]
    assert SECRET not in r.full_url
    assert r.get_header('X-cg-pro-api-key')==SECRET

def test_api_precision_preserved():
    o=Opener([{'value':0.1}]);d=Client(SECRET,opener=o).get('/ping')
    assert d['value']=='0.1'

@pytest.mark.parametrize('path',['https://evil.example/','//evil.example/','/../.env','/ping?x=1'])
def test_api_refuses_untrusted_paths(path):
    with pytest.raises(ValueError):Client(SECRET).get(path)

def test_api_errors_do_not_echo_keys():
    c=Client(SECRET,opener=Opener([http_error(401)]))
    with pytest.raises(APIError) as e:c.get('/ping')
    assert SECRET not in str(e.value) and e.value.status==401

def test_network_errors_sanitized():
    with pytest.raises(APIError) as e:Client(SECRET,opener=Opener([URLError(SECRET)])).get('/ping')
    assert SECRET not in str(e.value)

def test_rate_limit_retry_bounded():
    o=Opener([http_error(429),http_error(429),http_error(429)])
    with pytest.raises(APIError) as e:Client(SECRET,opener=o,sleep=lambda _:None).get('/ping')
    assert e.value.status==429 and len(o.requests)==3

def test_retry_then_success():
    o=Opener([http_error(503),{'ok':True}]);assert Client(SECRET,opener=o,sleep=lambda _:None).get('/ping')['ok'] is True

def test_redirect_handler_does_not_follow():
    assert NoRedirect().redirect_request(None,None,302,'',{},'https://evil.example') is None

@pytest.mark.parametrize('url',['http://example.org','https://localhost','https://127.0.0.1','https://[::1]','https://169.254.169.254/latest','https://user:pass@example.org','https://example.org:8443','file:///etc/passwd','https://example.org/\nHeader:x'])
def test_unsafe_targets_rejected(url):
    with pytest.raises(ValueError):safe_target(url)

def test_dns_private_ip_rejected(monkeypatch):
    monkeypatch.setattr('socket.getaddrinfo',lambda *args,**kw:[(2,1,6,'',('10.0.0.1',443))])
    with pytest.raises(ValueError):safe_target('https://example.org')

def test_mixed_public_private_dns_rejected(monkeypatch):
    monkeypatch.setattr('socket.getaddrinfo',lambda *args,**kw:[(2,1,6,'',('8.8.8.8',443)),(2,1,6,'',('10.0.0.1',443))])
    with pytest.raises(ValueError):safe_target('https://example.org')

def test_dns_resolved_once_for_pinned_target(monkeypatch):
    monkeypatch.setattr('socket.getaddrinfo',lambda *args,**kw:[(2,1,6,'',('8.8.8.8',443))])
    host,ip,path=safe_target('https://example.org/docs?q=a')
    assert (host,ip,path)==('example.org','8.8.8.8','/docs?q=a')

def test_extract_removes_script_and_keeps_source_links():
    d=extract_page('<title>Economics</title><script>do bad things</script><p>Token utility</p><a href="/tokenomics">Read docs</a>','https://example.org')
    assert 'do bad things' not in d['text'] and 'Token utility' in d['text']
    assert 'https://example.org/tokenomics' in d['links']
