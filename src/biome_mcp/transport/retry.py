"""RetryPolicy — configurable retry parameters for transport operations."""
from dataclasses import dataclass


@dataclass
class RetryPolicy:  # dsl/models/retry-policy.data-contract
    max_retries: int = 3
    backoff_min_s: float = 0.5
    backoff_max_s: float = 30.0
    session_timeout: float = 300.0
