"""전체 파이프라인: bag 읽기 -> 요약 -> 프롬프트 -> Ollama 호출 -> 검증 -> 리포트 저장.

실행(run) 폴더 구조:
    analysis/<run_name>/
        bagfiles/   원본 rosbag (ros2 bag record 결과)
        prompts/    이번 실행에서 Ollama로 보낸 프롬프트 원문
        results/    Ollama 원본 응답 + 검증된 analysis.json/analysis.md

사용법:
    source /opt/ros/humble/setup.bash && source ros/install/setup.bash
    OLLAMA_HOST=http://192.168.230.24:11434 python3 -m analysis.analyze analysis/test_run_01
"""
from __future__ import annotations

import sys
from pathlib import Path

from analysis.bag_reader import read_bag
from analysis.summarize import summarize_bag
from analysis.prompt import build_cause_prompt
from analysis.llm_client import call_ollama
from analysis.validate import validate_response
from analysis.report import write_report


def analyze(run_dir: str) -> None:
    run_dir = Path(run_dir)
    run_name = run_dir.name
    bagfiles_dir = run_dir / "bagfiles"
    prompts_dir = run_dir / "prompts"
    results_dir = run_dir / "results"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    print(f"[1/5] bag 읽는 중: {bagfiles_dir}")
    bag = read_bag(bagfiles_dir)

    print("[2/5] 요약 생성 중")
    summary = summarize_bag(bag, run_name)

    print("[3/5] 프롬프트 생성 중")
    prompt = build_cause_prompt(summary)
    prompt_path = prompts_dir / "cause_prompt.txt"
    prompt_path.write_text(prompt, encoding="utf-8")

    print("[4/5] Ollama 호출 중")
    content, raw_response_text = call_ollama(prompt)
    raw_path = results_dir / "ollama_raw_response.txt"
    raw_path.write_text(raw_response_text, encoding="utf-8")

    print("[5/5] 검증 및 리포트 저장 중")
    analysis = validate_response(content)
    json_path, md_path = write_report(results_dir, summary, analysis)

    print(f"완료:\n  프롬프트: {prompt_path}\n  원본 응답: {raw_path}\n  리포트: {json_path}, {md_path}")
    print(f"상태: {analysis.get('status')}")
    print(analysis.get("overall_assessment", ""))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("사용법: python3 -m analysis.analyze analysis/<run_name>")
        sys.exit(1)
    analyze(sys.argv[1])
