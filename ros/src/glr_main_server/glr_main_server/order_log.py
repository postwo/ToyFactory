"""주문 단계 결과를 JSON Lines 로 남긴다 (주문 ID마다 파일 하나). 단계별 성공률·실패 원인 분포 차트용."""
import json
import threading
from pathlib import Path
from typing import Any


class OrderLog:
    def __init__(self, directory: str | Path) -> None:
        self.dir = Path(directory).expanduser()
        self._lock = threading.Lock()

    def path(self, order_id: str) -> Path:
        return self.dir / f'{order_id}.jsonl'

    def write(self, order_id: str, record: dict[str, Any]) -> None:
        with self._lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.path(order_id), 'a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False) + '\n')

    def read(self, order_id: str) -> list[dict[str, Any]]:
        p = self.path(order_id)
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text(encoding='utf-8').splitlines() if line.strip()]
