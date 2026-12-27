"""HTTP listeners bound to numeric IPv4 loopback only."""

from http.server import ThreadingHTTPServer
from socketserver import TCPServer


class LocalHTTPServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # HTTPServer also resolves the local hostname, which can block offline.
        # Both local APIs address the bound socket by its literal IP and port.
        if self.server_address[0] != "127.0.0.1":
            raise ValueError("Expected IPv4 loopback")
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address
