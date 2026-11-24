"""요약 JSON + 프롬프트 템플릿(prompts/cause.md)을 합쳐 최종 프롬프트를 만든다."""
from __future__ import annotations

import json
from pathlib import Path

TEMPLATE_PATH = Path(__file__).parent / "prompts" / "cause.md"
FR5_TEMPLATE_PATH = Path(__file__).parent / "prompts" / "fr5_cause.md"
# 실행 이름은 LLM 판단을 흐릴 수 있어(예: 이름에 원인을 적어 둔 경우) FR5 프롬프트에는 넣지 않는다
FR5_HIDDEN_KEYS = ("run",)


def build_cause_prompt(summary: dict) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    summary_json = json.dumps(summary, ensure_ascii=False, indent=2)
    return template.replace("{summary_json}", summary_json)


def build_fr5_prompt(summary: dict) -> str:
    template = FR5_TEMPLATE_PATH.read_text(encoding="utf-8")
    shown = {k: v for k, v in summary.items() if k not in FR5_HIDDEN_KEYS}
    return template.replace("{summary_json}", json.dumps(shown, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    import sys

    from analysis.bag_reader import read_bag
    from analysis.summarize import summarize_bag

    bag_path = sys.argv[1]
    run_name = sys.argv[2] if len(sys.argv) > 2 else bag_path.rstrip("/").split("/")[-1]
    summary = summarize_bag(read_bag(bag_path), run_name)
    print(build_cause_prompt(summary))
