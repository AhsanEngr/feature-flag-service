from typing import Dict
from threading import Lock

class Metrics:
    def __init__(self) -> None:
        self._lock = Lock()
        self._counters: Dict[str, int] = {
            "evaluations_total": 0,
            "admin_writes_total": 0,
            "audits_total": 0,
        }

    def inc(self, key: str, n: int = 1) -> None:
        with self._lock:
            self._counters[key] = self._counters.get(key, 0) + n

    def get_all(self) -> Dict[str, int]:
        with self._lock:
            return dict(self._counters)

metrics = Metrics()

