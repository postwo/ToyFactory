"""env_rules.yaml 읽기. 환경·보상·보기 스크립트가 함께 쓴다."""
import os

import yaml

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "env_rules.yaml")


def load_rules(path=PATH):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)
