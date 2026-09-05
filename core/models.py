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
class InstanceConfig:
    name: str
    url: str
    total_requests: int
    min_wait: float
    max_wait: float
    random_wait: bool = False
    proxy: ProxyConfig | None = None
@dataclass
class TargetConfig:
    url: str
    proxy: ProxyConfig | None = None

    def __post_init__(self):
        if not self.url:
            raise ValueError(
                "Target URL cannot be empty."
            )
            
@dataclass
class RunConfig:
    total_requests: int
    min_wait: float
    max_wait: float
    random_wait: bool = False

    def __post_init__(self):
        if self.total_requests < 1:
            raise ValueError(
                "total_requests must be at least 1."
            )

        if self.min_wait < 0:
            raise ValueError(
                "min_wait cannot be negative."
            )

        if self.max_wait < self.min_wait:
            raise ValueError(
                "max_wait cannot be less than min_wait."
            )