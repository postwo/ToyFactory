"""전체 파이프라인: 로그 읽기 -> 요약 -> 프롬프트 -> AI 서버 분석 -> 리포트 저장.

로그 종류는 실행 폴더를 보고 정한다:
    fr5_log/ 가 있으면  FR5 팔 로그 (fr5_reader, summarize_fr5, prompts/fr5_cause.md). ROS 가 필요 없다.
    아니면              LIMO rosbag (bagfiles/, bag_reader, summarize, prompts/cause.md). ROS 가 필요하다.

AI 서버(server/ai_server)가 Ollama 1차 분석 -> 넘김 조건이면 Claude Code 2차 분석 ->
둘 다 안 되면 규칙 기반 대체를 맡는다. Ollama 와 Claude Code 는 같은 프롬프트를 받는다.

실행(run) 폴더 구조:
    runs/<run_name>/            (저장소 루트, git 제외)
        bagfiles/   원본 rosbag (ros2 bag record 결과)  — LIMO
        fr5_log/    FR5 실행 로그 (형식: analysis/fake_fr5_log.py)  — FR5
        prompts/    이번 실행에서 보낸 프롬프트 원문
        results/    AI 서버 응답 원문 + analysis.json/analysis.md

사용법 (AI 서버를 먼저 띄운다. server/README.md 참고):
    source /opt/ros/humble/setup.bash && source ros/install/setup.bash
    export GLR_AI_TOKEN=<토큰>              # AI 서버와 같은 값
    python3 -m analysis.analyze runs/test_run_01 [시나리오 ID] [--no-fix]

FR5 실행이 실패하고 원인이 코드로 고칠 수 있는 것이면, 리포트 저장 뒤 코드를 고칠지 묻는다
(analysis/fix.py). --no-fix 를 주거나 터미널이 아니면 묻지 않는다.

FR5 는 멈춘 단계의 증거 사진(runs/<run>/evidence/*.jpg)을 만들어 경로만 AI 서버에 보낸다 (analysis/evidence.py).

시험용 옵션 (분석이 공정한지 볼 때. 실제 기록·결과를 건드리지 않는다):
    --blind          사람 메모(비상정지 이유 등)를 빼고 요약한다 (LLM 이 메모를 보고 맞히지 않게)
    --no-escalate    Claude Code 로 넘기지 않고, AI 서버의 넘김 기록(연속 원인)에도 남기지 않는다
    --out <폴더>      프롬프트·결과를 runs/<run>/ 대신 이 폴더에 쓴다
    --claude         Ollama 를 건너뛰고 Claude Code 로 분석한다 (사람이 요청할 때. 대시보드 "Claude로 분석")
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from analysis.ai_client import AiServerError, request_analysis
from analysis.fr5_reader import has_fr5_log, read_fr5_log
from analysis.prompt import build_cause_prompt, build_fr5_prompt
from analysis.report import write_report
from analysis.summarize_fr5 import summarize_fr5
from analysis.validate import FALLBACK

SCENARIO_RE = re.compile(r"(?:^|_)(S-?\d+)(?:_|$)")


def guess_scenario(run_name: str) -> str:
    """실행 폴더 이름(예: 20261015_1432_S3_1)에서 시나리오 ID 를 찾는다. 없으면 폴더 이름."""
    m = SCENARIO_RE.search(run_name)
    return m.group(1) if m else run_name


def analyze(run_dir: str, scenario: str | None = None, *, offer_fix: bool = True, blind: bool = False,
            no_escalate: bool = False, out_dir: str | None = None, force_claude: bool = False) -> dict:
    run_dir = Path(run_dir)
    run_name = run_dir.name
    base = Path(out_dir) if out_dir else run_dir
    prompts_dir = base / "prompts"
    results_dir = base / "results"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    is_fr5 = has_fr5_log(run_dir)
    if is_fr5:
        print(f"[1/5] FR5 로그 읽는 중: {run_dir / 'fr5_log'}")
        log = read_fr5_log(run_dir)
        if blind:   # 시험: 사람 메모를 빼고 요약한다
            log.events = [e for e in log.events if e.get("step") != "note"]
        # 넘김 기록(최근 원인, 30분 한도)이 LIMO 와 섞이지 않게 시나리오에 로봇 이름을 붙인다
        scenario = scenario or f"{log.meta.get('scenario') or guess_scenario(run_name)}/fr5"
        print("[2/5] 요약 생성 중")
        summary = summarize_fr5(log, run_name)
        print("[3/5] 프롬프트 생성 중")
        prompt = build_fr5_prompt(summary)
        # 증거 사진: Claude Code 로 넘길 때 AI 서버가 이 사진들만 읽게 한다 (Ollama 는 글만 받는다)
        from analysis.evidence import collect, stop_point
        step, item = stop_point(summary)
        evidence = collect(run_dir, log.vision, item, step)
        if evidence:
            print(f"  증거 사진 {len(evidence)}장: {run_dir / 'evidence'}")
    else:
        # rosbag 읽기는 ROS(rosbag2_py)가 있어야 해서 LIMO 로그일 때만 불러온다
        from analysis.bag_reader import read_bag
        from analysis.summarize import summarize_bag

        bagfiles_dir = run_dir / "bagfiles"
        scenario = scenario or guess_scenario(run_name)
        print(f"[1/5] bag 읽는 중: {bagfiles_dir}")
        bag = read_bag(bagfiles_dir)
        print("[2/5] 요약 생성 중")
        summary = summarize_bag(bag, run_name)
        print("[3/5] 프롬프트 생성 중")
        prompt = build_cause_prompt(summary)
        evidence = []
    prompt_path = prompts_dir / "cause_prompt.txt"
    prompt_path.write_text(prompt, encoding="utf-8")

    print(f"[4/5] AI 서버 분석 요청 중 (시나리오 {scenario})")
    raw_path = results_dir / "ai_server_response.json"
    try:
        response = request_analysis(prompt, summary, run_name, scenario, evidence=evidence, no_escalate=no_escalate,
                                    force_claude=force_claude)
        raw_path.write_text(json.dumps(response, ensure_ascii=False, indent=2), encoding="utf-8")
        analysis = {
            **response["analysis"],
            "source": response["source"],
            "escalated": response["escalated"],
            "escalation_reasons": response["escalation_reasons"],
            "attempts": response["attempts"],
            "needs_review": response.get("needs_review", False),
            "review_reason": response.get("review_reason"),
            "evidence": evidence,
        }
    except AiServerError as exc:
        # 분석 실패가 시나리오 판정을 바꾸지 않게, 이유만 남기고 끝낸다
        print(f"  AI 서버 분석 실패: {exc}")
        analysis = {**FALLBACK, "overall_assessment": f"근거 부족: {exc}", "source": None}

    print("[5/5] 리포트 저장 중")
    json_path, md_path = write_report(results_dir, summary, analysis)

    print(f"완료:\n  프롬프트: {prompt_path}\n  리포트: {json_path}, {md_path}")
    print(f"상태: {analysis.get('status')}  분석 단계: {analysis.get('source')}")
    print(analysis.get("overall_assessment", ""))

    # 코드 수정 제안은 FR5 키팅만 (허용 폴더가 키팅 기준). 터미널에서 직접 돌릴 때만 묻는다.
    if offer_fix and is_fr5 and sys.stdin.isatty():
        from analysis.fix import run_fix

        print("[6] 코드 수정 확인")
        run_fix(run_dir, summary, analysis)
    return analysis


if __name__ == "__main__":
    args = sys.argv[1:]
    out = None
    if "--out" in args:
        i = args.index("--out")
        out = args[i + 1] if i + 1 < len(args) else None
        del args[i:i + 2]
    flags = {a for a in args if a.startswith("--")}
    argv = [a for a in args if not a.startswith("--")]
    if not argv or (flags - {"--no-fix", "--blind", "--no-escalate", "--claude"}):
        print("사용법: python3 -m analysis.analyze runs/<run_name> [시나리오 ID] [--no-fix] [--blind] [--no-escalate] "
              "[--claude] [--out 폴더]")
        sys.exit(1)
    analyze(argv[0], argv[1] if len(argv) > 1 else None, offer_fix="--no-fix" not in flags,
            blind="--blind" in flags, no_escalate="--no-escalate" in flags, out_dir=out, force_claude="--claude" in flags)
