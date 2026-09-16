"""Tests for the public-IP health check.

The SOCKS5 exchange is driven against a
fake socket, so no real tunnel or network is
needed.
"""

import io
import unittest
from unittest import mock

from core.ip_check import (
    IpCheckError,
    IpCheckService,
    extract_ip,
)
from core.models import ProxyConfig


def greeting_reply(method=0x00):
    return bytes([0x05, method])


def auth_reply(status=0x00):
    return bytes([0x01, status])


def connect_reply(rep=0x00, atyp=0x01):
    return bytes(
        [0x05, rep, 0x00, atyp]
        + [0] * 4
        + [0, 0]
    )


HTTP_OK = (
    b"HTTP/1.1 200 OK\r\n"
    b"Content-Length: 12\r\n"
    b"\r\n"
    b"93.184.216.3"
)


class FakeSocket:
    """Replays canned handshake bytes and
    records what the client sent."""

    def __init__(self, script, http=HTTP_OK):
        self.script = list(script)
        self.http = http
        self.sent = bytearray()
        self.closed = False

    def recv(self, count):
        if not self.script:
            return b""

        chunk = self.script[0]

        if len(chunk) <= count:
            self.script.pop(0)
            return chunk

        self.script[0] = chunk[count:]
        return chunk[:count]

    def sendall(self, data):
        self.sent.extend(data)

    def makefile(self, mode="rb"):
        return io.BytesIO(self.http)

    def settimeout(self, timeout):
        pass

    def close(self):
        self.closed = True


def make_proxy(**overrides):
    defaults = dict(
        type="socks5",
        host="127.0.0.1",
        port=10001,
    )
    defaults.update(overrides)
    return ProxyConfig(**defaults)


def make_service(endpoint="http://api.ipify.org"):
    return IpCheckService(
        endpoint=endpoint,
        timeout=5.0,
    )


class ExtractIpTests(unittest.TestCase):

    def test_plain_address(self):
        self.assertEqual(
            extract_ip("93.184.216.3"), "93.184.216.3"
        )

    def test_address_with_whitespace(self):
        self.assertEqual(
            extract_ip("  93.184.216.3\n"),
            "93.184.216.3",
        )

    def test_address_inside_json(self):
        self.assertEqual(
            extract_ip('{"ip":"93.184.216.3"}'),
            "93.184.216.3",
        )

    def test_address_inside_html(self):
        self.assertEqual(
            extract_ip("<html>93.184.216.3</html>"),
            "93.184.216.3",
        )

    def test_no_address(self):
        self.assertIsNone(extract_ip("no address here"))

    def test_empty(self):
        self.assertIsNone(extract_ip(""))


class SocksHandshakeTests(unittest.TestCase):

    def run_check(self, socket_, proxy=None,
                  endpoint="http://api.ipify.org"):
        service = make_service(endpoint)

        with mock.patch(
            "core.ip_check.socket.create_connection",
            return_value=socket_,
        ):
            return service.check(
                proxy or make_proxy()
            )

    def test_returns_the_public_ip(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()]
        )

        self.assertEqual(
            self.run_check(socket_), "93.184.216.3"
        )

    def test_sends_socks5_greeting(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()]
        )

        self.run_check(socket_)

        self.assertEqual(
            bytes(socket_.sent[:3]),
            bytes([0x05, 0x01, 0x00]),
        )

    def test_requests_connect_to_the_endpoint_host(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()]
        )

        self.run_check(socket_)

        sent = bytes(socket_.sent)

        # CONNECT to api.ipify.org:80 as a
        # domain name (ATYP 0x03).
        self.assertIn(
            bytes([0x05, 0x01, 0x00, 0x03]), sent
        )
        self.assertIn(b"api.ipify.org", sent)
        self.assertIn(b"\x00\x50", sent)

    def test_sends_http_get_after_handshake(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()]
        )

        self.run_check(socket_)

        self.assertIn(
            b"GET / HTTP/1.1", bytes(socket_.sent)
        )

    def test_uses_credentials_when_configured(self):
        socket_ = FakeSocket(
            [
                greeting_reply(0x02),
                auth_reply(0x00),
                connect_reply(),
            ]
        )

        proxy = make_proxy(
            username="user", password="secret"
        )

        self.assertEqual(
            self.run_check(socket_, proxy),
            "93.184.216.3",
        )

        self.assertIn(
            b"\x01\x04user\x06secret",
            bytes(socket_.sent),
        )

    def test_closes_the_socket(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()]
        )

        self.run_check(socket_)

        self.assertTrue(socket_.closed)

    def test_rejects_non_socks5_proxy(self):
        service = make_service()

        with self.assertRaises(IpCheckError):
            service.check(
                ProxyConfig(
                    type="http",
                    host="127.0.0.1",
                    port=8080,
                )
            )

    def test_unreachable_proxy_reports_the_endpoint(self):
        service = make_service()

        with mock.patch(
            "core.ip_check.socket.create_connection",
            side_effect=OSError("connection refused"),
        ):
            with self.assertRaises(IpCheckError) as context:
                service.check(make_proxy())

        self.assertIn(
            "127.0.0.1:10001", str(context.exception)
        )

    def test_authentication_failure(self):
        socket_ = FakeSocket(
            [
                greeting_reply(0x02),
                auth_reply(0x01),
            ]
        )

        with self.assertRaises(IpCheckError) as context:
            self.run_check(
                socket_,
                make_proxy(
                    username="user",
                    password="wrong",
                ),
            )

        self.assertIn(
            "authentication failed",
            str(context.exception).lower(),
        )

    def test_no_acceptable_methods(self):
        socket_ = FakeSocket([greeting_reply(0xFF)])

        with self.assertRaises(IpCheckError) as context:
            self.run_check(socket_)

        self.assertIn(
            "authentication",
            str(context.exception).lower(),
        )

    def test_connection_refused_by_proxy(self):
        """Socks reply 0x05 means the proxy
        could not reach the endpoint — the
        signature of a tunnel whose VPS has no
        outbound route."""

        socket_ = FakeSocket(
            [greeting_reply(), connect_reply(rep=0x05)]
        )

        with self.assertRaises(IpCheckError) as context:
            self.run_check(socket_)

        self.assertIn(
            "connection refused",
            str(context.exception).lower(),
        )

    def test_host_unreachable_by_proxy(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply(rep=0x04)]
        )

        with self.assertRaises(IpCheckError) as context:
            self.run_check(socket_)

        self.assertIn(
            "host unreachable",
            str(context.exception).lower(),
        )

    def test_truncated_handshake(self):
        socket_ = FakeSocket([])

        with self.assertRaises(IpCheckError) as context:
            self.run_check(socket_)

        self.assertIn(
            "closed the connection",
            str(context.exception),
        )

    def test_wrong_socks_version(self):
        socket_ = FakeSocket(
            [bytes([0x04, 0x00])]
        )

        with self.assertRaises(IpCheckError):
            self.run_check(socket_)

    def test_http_error_status(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()],
            http=(
                b"HTTP/1.1 503 Service Unavailable\r\n"
                b"Content-Length: 0\r\n\r\n"
            ),
        )

        with self.assertRaises(IpCheckError) as context:
            self.run_check(socket_)

        self.assertIn("503", str(context.exception))

    def test_response_without_an_ip(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()],
            http=(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Length: 7\r\n\r\n"
                b"unknown"
            ),
        )

        with self.assertRaises(IpCheckError) as context:
            self.run_check(socket_)

        self.assertIn(
            "did not return an IP",
            str(context.exception),
        )

    def test_ipv4_literal_endpoint_uses_ip_atyp(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()]
        )

        self.run_check(
            socket_, endpoint="http://93.184.216.3/"
        )

        self.assertIn(
            bytes([0x05, 0x01, 0x00, 0x01]),
            bytes(socket_.sent),
        )


class TlsTests(unittest.TestCase):

    def test_https_endpoint_wraps_the_socket_in_tls(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()]
        )

        context = mock.Mock()
        context.wrap_socket.return_value = socket_

        with mock.patch(
            "core.ip_check.socket.create_connection",
            return_value=socket_,
        ), mock.patch(
            "core.ip_check.ssl.create_default_context",
            return_value=context,
        ):
            result = make_service(
                "https://api.ipify.org"
            ).check(make_proxy())

        self.assertEqual(result, "93.184.216.3")

        context.wrap_socket.assert_called_once_with(
            socket_,
            server_hostname="api.ipify.org",
        )

    def test_http_endpoint_skips_tls(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()]
        )

        context = mock.Mock()

        with mock.patch(
            "core.ip_check.socket.create_connection",
            return_value=socket_,
        ), mock.patch(
            "core.ip_check.ssl.create_default_context",
            return_value=context,
        ):
            make_service(
                "http://api.ipify.org"
            ).check(make_proxy())

        context.wrap_socket.assert_not_called()

    def test_endpoint_is_configurable(self):
        socket_ = FakeSocket(
            [greeting_reply(), connect_reply()],
            http=(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Length: 12\r\n\r\n"
                b"203.0.113.99"
            ),
        )

        result = TlsTests._run(
            socket_,
            "http://icanhazip.com/whatismyip",
        )

        self.assertEqual(result, "203.0.113.99")

        self.assertIn(
            b"GET /whatismyip HTTP/1.1",
            bytes(socket_.sent),
        )

    @staticmethod
    def _run(socket_, endpoint):
        service = make_service(endpoint)

        with mock.patch(
            "core.ip_check.socket.create_connection",
            return_value=socket_,
        ):
            return service.check(make_proxy())


if __name__ == "__main__":
    unittest.main()
