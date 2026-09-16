"""Verify the public IP a proxy endpoint
actually exits from.

An open SOCKS port proves nothing on its
own: the tunnel can be up while traffic
still leaves through the local machine, or
through a different VPS than intended. So
the check drives a real request through the
proxy and asks a public endpoint what IP it
saw.

Implemented against the standard library,
so the check adds no dependency: a minimal
SOCKS5 client (RFC 1928), the optional
username/password handshake (RFC 1929),
then a plain HTTP(S) GET over the resulting
socket.

The endpoint is configurable and isolated
here — nothing else in the application
knows which IP service is used, so another
one can be configured later.
"""

import http.client
import ipaddress
import re
import socket
import ssl
from urllib.parse import urlsplit

from core.models import ProxyConfig


DEFAULT_IP_CHECK_ENDPOINT = (
    "https://api.ipify.org"
)

SOCKS_VERSION = 5

# Authentication methods (RFC 1928)
AUTH_NONE = 0x00
AUTH_USERNAME_PASSWORD = 0x02
AUTH_NO_ACCEPTABLE = 0xFF

# Commands and address types
CMD_CONNECT = 0x01

ATYP_IPV4 = 0x01
ATYP_DOMAIN = 0x03
ATYP_IPV6 = 0x04

# Reply codes worth naming: these are the
# failures that actually show up when a VPS
# or its SSH tunnel is in a bad state.
REPLY_MESSAGES = {
    0x01: "general SOCKS server failure",
    0x02: "connection not allowed by ruleset",
    0x03: "network unreachable",
    0x04: "host unreachable",
    0x05: "connection refused",
    0x06: "TTL expired",
    0x07: "command not supported",
    0x08: "address type not supported",
}

IPV4_PATTERN = re.compile(
    r"\b\d{1,3}(?:\.\d{1,3}){3}\b"
)


class IpCheckError(RuntimeError):
    """Raised when the public IP cannot be
    determined through the given proxy."""


def extract_ip(text: str) -> str | None:
    """Pull an IP address out of an IP-check
    response. Plain-text services return the
    bare address; others wrap it in JSON or
    HTML, so fall back to a scan."""

    candidate = (text or "").strip()

    if not candidate:
        return None

    # A bare address (api.ipify.org,
    # icanhazip.com, ipinfo.io/ip).
    try:
        return str(ipaddress.ip_address(candidate))

    except ValueError:
        pass

    match = IPV4_PATTERN.search(candidate)

    if match:
        return match.group(0)

    return None


class IpCheckService:
    """Resolve the public IP seen by a request
    routed through a SOCKS5 proxy."""

    def __init__(
        self,
        endpoint: str = DEFAULT_IP_CHECK_ENDPOINT,
        timeout: float = 15.0,
    ):
        self.endpoint = endpoint
        self.timeout = timeout

    def check(self, proxy: ProxyConfig) -> str:
        """Return the public IP of the given
        SOCKS5 endpoint, or raise
        IpCheckError explaining why not."""

        parts = urlsplit(self.endpoint)

        host = parts.hostname

        if not host:
            raise IpCheckError(
                f"Invalid IP check endpoint: "
                f"{self.endpoint}"
            )

        secure = parts.scheme != "http"

        port = parts.port or (
            443 if secure else 80
        )

        path = parts.path or "/"

        if parts.query:
            path = f"{path}?{parts.query}"

        socket_ = self._open_through_proxy(
            proxy,
            host,
            port,
            secure,
        )

        try:
            return self._fetch_ip(
                socket_,
                host,
                port,
                path,
                secure,
            )

        finally:
            try:
                socket_.close()

            except OSError:
                pass

    # ---------------------------------
    # Transport
    # ---------------------------------

    def _open_through_proxy(
        self,
        proxy: ProxyConfig,
        host: str,
        port: int,
        secure: bool,
    ):
        """Open a TCP connection to host:port by
        way of the SOCKS5 proxy, then wrap it in
        TLS when the endpoint is https."""

        if proxy.type != "socks5":
            raise IpCheckError(
                "The IP check requires a socks5 "
                f"proxy, got '{proxy.type}'."
            )

        try:
            raw = socket.create_connection(
                (proxy.host, proxy.port),
                timeout=self.timeout,
            )

        except OSError as error:
            raise IpCheckError(
                f"Cannot reach the proxy at "
                f"{proxy.host}:{proxy.port} → "
                f"{error}"
            ) from error

        raw.settimeout(self.timeout)

        try:
            self._negotiate(raw, proxy)
            self._request_connect(
                raw,
                host,
                port,
            )

        except Exception:
            try:
                raw.close()

            except OSError:
                pass

            raise

        if not secure:
            return raw

        try:
            context = ssl.create_default_context()

            return context.wrap_socket(
                raw,
                server_hostname=host,
            )

        except (OSError, ssl.SSLError) as error:
            raw.close()

            raise IpCheckError(
                f"TLS handshake with {host} "
                f"failed → {error}"
            ) from error

    def _negotiate(
        self,
        socket_,
        proxy: ProxyConfig,
    ):
        """SOCKS5 greeting and method choice."""

        if proxy.username:
            methods = [AUTH_NONE, AUTH_USERNAME_PASSWORD]

        else:
            methods = [AUTH_NONE]

        socket_.sendall(
            bytes(
                [
                    SOCKS_VERSION,
                    len(methods),
                    *methods,
                ]
            )
        )

        version, method = recv_exact(socket_, 2)

        if version != SOCKS_VERSION:
            raise IpCheckError(
                "Proxy did not answer with SOCKS5 "
                f"(version {version})."
            )

        if method == AUTH_NO_ACCEPTABLE:
            raise IpCheckError(
                "Proxy rejected every authentication "
                "method offered."
            )

        if method == AUTH_USERNAME_PASSWORD:
            self._authenticate(socket_, proxy)

        elif method != AUTH_NONE:
            raise IpCheckError(
                "Proxy chose an unsupported "
                f"authentication method "
                f"(0x{method:02x})."
            )

    @staticmethod
    def _authenticate(
        socket_,
        proxy: ProxyConfig,
    ):
        """RFC 1929 username/password exchange."""

        username = (
            proxy.username or ""
        ).encode("utf-8")

        password = (
            proxy.password or ""
        ).encode("utf-8")

        if len(username) > 255 or len(password) > 255:
            raise IpCheckError(
                "Proxy username or password is "
                "longer than 255 bytes."
            )

        socket_.sendall(
            bytes(
                [
                    0x01,
                    len(username),
                    *username,
                    len(password),
                    *password,
                ]
            )
        )

        _, status = recv_exact(socket_, 2)

        if status != 0x00:
            raise IpCheckError(
                "Proxy authentication failed."
            )

    @staticmethod
    def _request_connect(
        socket_,
        host: str,
        port: int,
    ):
        """Ask the proxy to connect to the
        target and check its reply."""

        try:
            address = ipaddress.ip_address(host)

            if address.version == 4:
                atyp = ATYP_IPV4

            else:
                atyp = ATYP_IPV6

            encoded = address.packed

        except ValueError:
            encoded = host.encode("idna")
            atyp = ATYP_DOMAIN

            if len(encoded) > 255:
                raise IpCheckError(
                    f"Hostname too long: {host}"
                )

        request = bytearray(
            [
                SOCKS_VERSION,
                CMD_CONNECT,
                0x00,
                atyp,
            ]
        )

        if atyp == ATYP_DOMAIN:
            request.append(len(encoded))

        request.extend(encoded)
        request.extend(port.to_bytes(2, "big"))

        socket_.sendall(bytes(request))

        reply = recv_exact(socket_, 4)

        if reply[0] != SOCKS_VERSION:
            raise IpCheckError(
                "Proxy replied with an unexpected "
                f"SOCKS version ({reply[0]})."
            )

        if reply[1] != 0x00:
            reason = REPLY_MESSAGES.get(
                reply[1],
                f"unknown SOCKS error "
                f"(0x{reply[1]:02x})",
            )

            raise IpCheckError(
                f"Proxy could not reach {host}:"
                f"{port} → {reason}"
            )

        # Consume the bound address so the
        # stream is positioned at the payload.
        bound_atyp = reply[3]

        if bound_atyp == ATYP_IPV4:
            recv_exact(socket_, 4)

        elif bound_atyp == ATYP_IPV6:
            recv_exact(socket_, 16)

        elif bound_atyp == ATYP_DOMAIN:
            (length,) = recv_exact(socket_, 1)
            recv_exact(socket_, length)

        else:
            raise IpCheckError(
                "Proxy replied with an unsupported "
                f"address type (0x{bound_atyp:02x})."
            )

        recv_exact(socket_, 2)

    def _fetch_ip(
        self,
        socket_,
        host: str,
        port: int,
        path: str,
        secure: bool,
    ) -> str:
        """Send the GET and read the address
        out of the response body."""

        host_header = (
            host if port in (80, 443)
            else f"{host}:{port}"
        )

        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            "Accept: text/plain\r\n"
            "User-Agent: url-request-sender\r\n"
            "Connection: close\r\n"
            "\r\n"
        )

        try:
            socket_.sendall(
                request.encode("ascii")
            )

            response = http.client.HTTPResponse(
                socket_
            )

            response.begin()

            body = response.read(65536)

        except (OSError, ssl.SSLError) as error:
            raise IpCheckError(
                f"Request to {self.endpoint} "
                f"failed → {error}"
            ) from error

        except http.client.HTTPException as error:
            raise IpCheckError(
                f"{self.endpoint} returned an "
                f"invalid HTTP response → {error}"
            ) from error

        if response.status >= 400:
            raise IpCheckError(
                f"{self.endpoint} returned HTTP "
                f"{response.status}."
            )

        public_ip = extract_ip(
            body.decode("utf-8", errors="replace")
        )

        if not public_ip:
            raise IpCheckError(
                f"{self.endpoint} did not return an "
                f"IP address."
            )

        return public_ip


def recv_exact(socket_, count: int) -> bytes:
    """Read exactly count bytes, or raise:
    SOCKS replies are fixed-width and a short
    read means the tunnel dropped."""

    chunks = bytearray()

    while len(chunks) < count:
        chunk = socket_.recv(count - len(chunks))

        if not chunk:
            raise IpCheckError(
                "The proxy closed the connection "
                "mid-handshake."
            )

        chunks.extend(chunk)

    return bytes(chunks)
