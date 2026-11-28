"""system.yaml 로딩과 도메인 번호 결정. 설정값은 코드에 두지 않는다."""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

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


class EnvOverrides:
    """환경 변수로 system.yaml 의 값을 덮어쓴다. 주소·포트처럼 PC·공유기마다 달라지는 값을 소스·설정 파일에 고정하지 않으려는 것이다.

    환경 변수 -> (설정 위치, 형변환). 값이 비어 있으면 무시한다. 새 항목은 SPEC 에 한 줄 더하면 된다.
    """
    SPEC: dict[str, tuple[tuple[str, str], type]] = {
        'GLR_PC1_IP': (('network', 'pc1_ip'), str),
        'GLR_PC2_IP': (('network', 'pc2_ip'), str),
        'GLR_LIMO_IP': (('network', 'limo_ip'), str),
        'GLR_AI_SERVER_URL': (('network', 'ai_server_url'), str),
        'GLR_API_HOST': (('main_server', 'host'), str),
        'GLR_API_PORT': (('main_server', 'port'), int),
        'GLR_MAIN_SERVER_URL': (('main_server', 'url'), str),
    }

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self._env = os.environ if environ is None else environ

    def apply(self, cfg: dict) -> dict:
        """cfg 를 제자리에서 고쳐 돌려준다. 형이 안 맞는 값(예: 숫자가 아닌 포트)은 어느 변수 탓인지 알려 주며 실패한다."""
        for name, ((section, key), cast) in self.SPEC.items():
            raw = self._env.get(name, '').strip()
            if not raw:
                continue
            try:
                value = cast(raw)
            except ValueError as e:
                raise ValueError(f'환경 변수 {name}={raw!r} 를 {cast.__name__} 로 바꿀 수 없다') from e
            cfg.setdefault(section, {})[key] = value
        return cfg


def load_config(path: Path | None = None, overrides: EnvOverrides | None = None) -> dict:
    with open(path or find_config_path(), encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    return (overrides or EnvOverrides()).apply(cfg)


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
