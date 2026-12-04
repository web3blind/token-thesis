"""Local synthetic stdio fixture; no provider/network client is constructed."""
import sys
from pathlib import Path
from test_investor import InvestorClient
from token_thesis.server import make_server
from token_thesis.service import Research
from token_thesis.store import Store


class ChangingClient(InvestorClient):
    observations = 0

    def get(self, path, params=None):
        data = super().get(path, params)
        if path.endswith('/tickers'):
            self.observations += 1
            data['tickers'][0]['cost_to_move_down_usd'] = ('1e100000' if len(sys.argv) > 2 and sys.argv[2] == 'oversized_depth'
                else '80' if self.observations == 1 else '90')
        return data


if __name__ == '__main__':
    make_server(Research(ChangingClient(), Store(Path(sys.argv[1])), control_probe=lambda m: {})).run(transport='stdio')
