"""Synthetic market observations for UX contracts; no provider constructed."""
import sys
from pathlib import Path
from test_investor import InvestorClient
from token_thesis.server import make_server
from token_thesis.service import Research
from token_thesis.store import Store


class WideSpreadClient(InvestorClient):
    def get(self, path, params=None):
        data = super().get(path, params)
        if path.endswith('/tickers'):
            data['tickers'][0].update(bid_ask_spread_percentage='6.25', cost_to_move_down_usd='0')
        return data


if __name__ == '__main__':
    make_server(Research(WideSpreadClient(), Store(Path(sys.argv[1])),
                         control_probe=lambda m: {})).run(transport='stdio')
