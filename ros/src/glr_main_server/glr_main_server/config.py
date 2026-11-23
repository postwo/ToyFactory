"""system.yaml 로딩과 도메인 번호 결정. 설정값은 코드에 두지 않는다."""
import os
from dataclasses import dataclass
from pathlib import Path

import yaml


def find_config_path() -> Path:
    env = os.environ.get('GLR_CONFIG')
    if env:
        return Path(env)
    # glr_bringup 과의 패키지 의존 순환을 피하려고 런타임에 찾는다.
    from ament_index_python.packages import get_package_share_directory
    return Path(get_package_share_directory('glr_bringup')) / 'config' / 'system.yaml'


@dataclass(frozen=True)
class Domains:
    limo: int
    control: int


def load_config(path: Path | None = None) -> dict:
    with open(path or find_config_path(), encoding='utf-8') as f:
        return yaml.safe_load(f)


def is_mock(cfg: dict) -> bool:
    return os.environ.get('GLR_MOCK') == '1' or bool(cfg.get('mock'))


def resolve_domains(cfg: dict, mock: bool) -> Domains:
    """mock 이면 실제 로봇 도메인(0/1)이 아닌 개발 도메인(10/11)만 쓴다."""
    d = cfg['domains']
    limo = int(os.environ.get('GLR_DOMAIN_ROBOT', d['mock_limo' if mock else 'limo']))
    ctrl = int(os.environ.get('GLR_DOMAIN_CONTROL', d['mock_control' if mock else 'control']))
    if limo == ctrl:
        raise ValueError(f'두 도메인이 같을 수 없다: {limo}')
    if mock and (limo in (d['limo'], d['control']) or ctrl in (d['limo'], d['control'])):
        raise ValueError('mock 모드에서는 실제 로봇 도메인에 연결할 수 없다')
    return Domains(limo=limo, control=ctrl)
