"""Network-free real stdlib HTTP parser, shared by transport regressions."""
import io
from http.client import HTTPResponse
import sys

from token_thesis.client import Client

MARKER = 'SYNTHETIC_PROVIDER_BODY_DO_NOT_ECHO'
KEY = 'synthetic-key-for-tests-only'


class Socket:
    def __init__(self, wire):
        self.wire = wire

    def makefile(self, *args):
        return io.BytesIO(self.wire)


class ProtocolOpener:
    def __init__(self, kind):
        self.kind = kind
        self.calls = 0

    def open(self, request, timeout):
        self.calls += 1
        wires = {
            'BadStatusLine': (MARKER + '\r\n').encode(),
            'LineTooLong': (MARKER * 2200 + '\r\n').encode(),
            'IncompleteRead': ('HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n1000\r\n' + MARKER).encode(),
        }
        response = HTTPResponse(Socket(wires[self.kind]))
        response.begin()
        return response


def client(kind):
    return Client(KEY, opener=ProtocolOpener(kind))


if __name__ == '__main__':
    from token_thesis.server import make_server
    from token_thesis.service import Research
    from token_thesis.store import Store
    from token_thesis.solana_risk import _unavailable

    make_server(Research(client(sys.argv[2]), Store(sys.argv[1]),
        control_probe=lambda mint: _unavailable(mint, 'synthetic_test_rpc_disabled'))).run(transport='stdio')
