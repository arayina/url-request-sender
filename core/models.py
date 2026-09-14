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
class TargetConfig:
    url: str
    proxy: ProxyConfig | None = None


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
