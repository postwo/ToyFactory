"""작업 셀 배치(layout.yaml) 읽기. 장면 생성(build_scene.py)과 환경(fr5_env.py)이 같은 값을 쓴다."""
import os

import yaml

from env_rules import load_rules

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "layout.yaml")


def load_layout(name=None, path=PATH):
    """name 이 없으면 env_rules.yaml 의 cell. 돌려주는 값에는 'name' 이 들어 있다."""
    name = name or load_rules()["cell"]
    with open(path, encoding="utf-8") as f:
        cells = yaml.safe_load(f)
    if name not in cells:
        raise KeyError(f"layout.yaml 에 없는 배치: {name} (있는 것: {', '.join(cells)})")
    return dict(cells[name], name=name)
