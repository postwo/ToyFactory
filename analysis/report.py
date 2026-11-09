"""검증된 분석 결과를 analysis.json(기계용)과 analysis.md(사람용)로 저장한다."""
from __future__ import annotations

import json
from pathlib import Path


def write_report(out_dir: str | Path, summary: dict, analysis: dict) -> tuple[Path, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    json_path = out_dir / "analysis.json"
    json_path.write_text(
        json.dumps({"summary": summary, "analysis": analysis}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    md_path = out_dir / "analysis.md"
    md_path.write_text(_to_markdown(summary, analysis), encoding="utf-8")

    return json_path, md_path


def _to_markdown(summary: dict, analysis: dict) -> str:
    lines = [
        f"# 로그 분석 리포트: {summary.get('run', '?')}",
        "",
        f"- 녹화 길이: {summary.get('duration_s')}초",
        f"- 상태: {analysis.get('status', '?')}",
        "",
        "## 종합 평가",
        analysis.get("overall_assessment", "(없음)"),
        "",
        "## 세부 발견",
    ]
    for finding in analysis.get("findings", []):
        lines.append(f"### {finding.get('anomaly', '(미지정)')}")
        for cause in finding.get("likely_causes", []):
            conf = cause.get("confidence")
            conf_str = f"{conf:.2f}" if isinstance(conf, (int, float)) else "N/A"
            lines.append(f"- **{cause.get('cause_code', '?')}** (확신도 {conf_str}): {cause.get('explanation', '')}")
        lines.append("")

    lines.append("## 권장 확인 방법")
    for check in analysis.get("recommended_checks", []):
        lines.append(f"- {check}")

    if "raw_response" in analysis:
        lines += ["", "## LLM 원본 응답 (해석 실패)", "```", analysis["raw_response"], "```"]

    return "\n".join(lines) + "\n"
