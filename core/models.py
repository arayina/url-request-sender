from dataclasses import dataclass


@dataclass
class InstanceConfig:
    name: str
    url: str
    total_requests: int
    min_wait: float
    max_wait: float
    random_wait: bool = False