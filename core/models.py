from dataclasses import dataclass


@dataclass
class ProxyConfig:
    type: str
    host: str
    port: int
    username: str | None = None
    password: str | None = None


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