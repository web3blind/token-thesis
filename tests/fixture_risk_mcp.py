"""Synthetic provider/RPC/source fixture using the production Research and MCP server."""
import sys
import token_thesis.service as service
from token_thesis.server import make_server
from token_thesis.store import Store
from token_thesis.web import extract_page
from test_risk_integration import RiskClient, controls, H1, H2

slot = 99

def probe(mint):
    global slot
    slot += 1
    result = controls(mint)
    result['provenance']['slot'] = slot
    return result


def page(url):
    body = '<p>Synthetic evidence only: ' + H1 + ' staking position.</p><p>' + H2 + ' exchange custody.</p>'
    return {'url':url, **extract_page(body, url)}

service.fetch_page = page
make_server(service.Research(RiskClient(), Store(sys.argv[1]), control_probe=probe)).run(transport='stdio')
