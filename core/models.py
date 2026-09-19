from dataclasses import dataclass


@dataclass
class ProxyConfig:
    type: str
    host: str
    port: int
    username: str | None = None
    password: str | None = None

    def __post_init__(self):
        if self.type not in {"http", "https", "socks5"}:
            raise ValueError(
                f"Unsupported proxy type: {self.type}"
            )

        if not self.host:
            raise ValueError(
                "Proxy host cannot be empty."
            )

        if not 1 <= self.port <= 65535:
            raise ValueError(
                "Proxy port must be between 1 and 65535."
            )


@dataclass
class ProxyServer:
    """A VPS reachable over SSH, used as an
    outbound gateway through a dynamic SOCKS5
    tunnel bound to localhost.

    This is deliberately NOT a ProxyConfig:
    the VPS host is the SSH endpoint, not a
    browser proxy. The browser proxy endpoint
    only appears once the tunnel is up, in
    the form 127.0.0.1:<local_socks_port>.
    """

    name: str
    host: str
    ssh_port: int = 22
    username: str = "root"
    local_socks_port: int = 10801

    private_key_path: str | None = None
    password: str | None = None

    enabled: bool = True

    def __post_init__(self):
        if not self.name or not self.name.strip():
            raise ValueError(
                "Proxy server name cannot be empty."
            )

        if not self.host or not self.host.strip():
            raise ValueError(
                "Proxy server host cannot be empty."
            )

        if not self.username or not self.username.strip():
            raise ValueError(
                "Proxy server username cannot be empty."
            )

        if not 1 <= self.ssh_port <= 65535:
            raise ValueError(
                "SSH port must be between 1 and 65535."
            )

        if not 1 <= self.local_socks_port <= 65535:
            raise ValueError(
                "Local SOCKS port must be between "
                "1 and 65535."
            )

    @property
    def endpoint(self) -> str:
        """The SSH endpoint, for display."""

        return (
            f"{self.username}@{self.host}:"
            f"{self.ssh_port}"
        )

    def get_local_proxy(self) -> ProxyConfig:
        """The browser-level proxy endpoint this
        server provides once its tunnel is up."""

        return ProxyConfig(
            type="socks5",
            host="127.0.0.1",
            port=self.local_socks_port,
        )


def find_local_port_collisions(
    servers: list["ProxyServer"],
) -> dict[int, list[str]]:
    """Map each local SOCKS port that more
    than one server claims to the names
    sharing it. Two tunnels cannot bind the
    same localhost port, so the overlap has
    to be caught before anything starts."""

    by_port: dict[int, list[str]] = {}

    for server in servers:
        by_port.setdefault(
            server.local_socks_port,
            [],
        ).append(server.name)

    return {
        port: names
        for port, names in by_port.items()
        if len(names) > 1
    }


def validate_unique_local_ports(
    servers: list["ProxyServer"],
):
    """Raise when two servers claim the same
    local SOCKS port."""

    collisions = find_local_port_collisions(
        servers
    )

    if not collisions:
        return

    details = " | ".join(
        f"port {port} used by "
        f"{', '.join(names)}"
        for port, names in sorted(
            collisions.items()
        )
    )

    raise ValueError(
        f"Local SOCKS ports must be unique: "
        f"{details}"
    )


@dataclass
class TargetConfig:
    url: str
    proxy: ProxyConfig | None = None
    name: str | None = None

    def __post_init__(self):
        if self.name is None:
            return

        self.name = self.name.strip() or None

        if self.name is None:
            return

        invalid = '\\/:*?"<>|'

        if (
            self.name in (".", "..")
            or any(char in self.name for char in invalid)
        ):
            raise ValueError(
                "Instance name cannot contain "
                "\\ / : * ? \" < > or |."
            )


@dataclass
class RunConfig:
    total_requests: int

    page_wait_min: float
    page_wait_max: float

    request_wait_min: float
    request_wait_max: float

    page_timeout_seconds: float = 30.0

    random_page_wait: bool = True
    random_request_wait: bool = True

    scroll_enabled: bool = False
    scroll_amount: float = 500.0
    scroll_interval: float = 1.0

    # Ticked: each request opens a visible
    # browser window. Unticked: requests run
    # in the background without any window.
    show_browser: bool = True

    def __post_init__(self):
        if self.total_requests < 1:
            raise ValueError(
                "total_requests must be at least 1."
            )

        if self.page_wait_min < 0:
            raise ValueError(
                "page_wait_min cannot be negative."
            )

        if self.page_wait_max < self.page_wait_min:
            raise ValueError(
                "page_wait_max cannot be less than page_wait_min."
            )

        if self.request_wait_min < 0:
            raise ValueError(
                "request_wait_min cannot be negative."
            )

        if self.request_wait_max < self.request_wait_min:
            raise ValueError(
                "request_wait_max cannot be less than request_wait_min."
            )

        if self.page_timeout_seconds <= 0:
            raise ValueError(
                "page_timeout_seconds must be greater than zero."
            )

        if self.scroll_enabled:

            if self.scroll_amount <= 0:
                raise ValueError(
                    "scroll_amount must be greater than zero."
                )

            if self.scroll_interval <= 0:
                raise ValueError(
                    "scroll_interval must be greater than zero."
                )


@dataclass
class InstanceConfig:
    name: str
    url: str

    total_requests: int

    page_wait_min: float
    page_wait_max: float

    request_wait_min: float
    request_wait_max: float

    page_timeout_seconds: float = 30.0

    random_page_wait: bool = True
    random_request_wait: bool = True

    scroll_enabled: bool = False
    scroll_amount: float = 500.0
    scroll_interval: float = 1.0

    show_browser: bool = True

    proxy: ProxyConfig | None = None
