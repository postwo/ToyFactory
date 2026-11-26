"""bridge.yaml 의 토픽·주기 설정. 주소와 경로 같은 PC 별 값은 .env 에 둔다."""
from dataclasses import dataclass

import yaml


@dataclass(frozen=True)
class ChannelSettings:
    topic: str
    rate_hz: float
    max_failures: int = 0

    def __post_init__(self):
        if not self.topic:
            raise ValueError("topic 이 비어 있습니다")
        if self.rate_hz <= 0:
            raise ValueError(f"rate_hz 는 0보다 커야 합니다: {self.rate_hz}")
        if self.max_failures < 0:
            raise ValueError(f"max_failures 는 0 이상이어야 합니다: {self.max_failures}")


def load(path):
    """{'joints': ChannelSettings, 'gripper': ChannelSettings} 를 돌려준다."""
    with open(path, encoding="utf-8") as file:
        data = yaml.safe_load(file)
    return {name: ChannelSettings(**data[name]) for name in ("joints", "gripper")}
