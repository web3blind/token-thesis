"""Synthetic provider-boundary stdio fixture; real Research, Store and MCP."""
import sys
from pathlib import Path
from test_investor import InvestorClient
from test_service import MINT, OTHER
from token_thesis.server import make_server
from token_thesis.service import Research
from token_thesis.store import Store
import token_thesis.service as service

class ReferenceClient(InvestorClient):
    def get(self, path, params=None):
        if path.endswith('/top_holders'):
            return {'data': {'attributes': {'address': MINT, 'holders': [
                {'address': OTHER, 'amount': '12', 'percentage': '3', 'label': 'Wallet 3'}]}}}
        result = super().get(path, params)
        if '/coins/solana/contract/' in path:
            result['links'] = {'blockchain_site': ['https://solscan.io/token/' + MINT,
                'https://explorer.solana.com/address/' + MINT.lower()]}
        return result

def forbidden(*args, **kwargs):
    raise AssertionError('Unexpected document/explorer HTTP')

if __name__ == '__main__':
    service.fetch_page = forbidden
    make_server(Research(ReferenceClient(), Store(Path(sys.argv[1])), control_probe=lambda m: {})).run(transport='stdio')
