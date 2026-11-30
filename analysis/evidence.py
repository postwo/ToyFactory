"""FR5 실행의 증거 사진: 멈추기 직전 단계의 카메라 사진을 jpg 로 모아 runs/<실행>/evidence/ 에 둔다.

분석 요청에는 사진 경로만 보내고, 사진을 읽는 것은 같은 PC 의 AI 서버다 (runs/ 안의 jpg 만).
2026-11-29: 오렌지 민무늬 면을 잡으려다(정면에 무늬 면) 사람이 비상정지한 실행에서, 로그 글에는 "앞 테두리 +0.1°" 만 있어
LLM 이 원인을 못 찾았다. 확인 자세 사진에는 무늬 면이 정면인 것이 그대로 보인다.

사진은 vision.jsonl 의 detail.photo (.npz: color, depth ...) 에서 컬러만 꺼낸다. 칸 찾기처럼 결과를 그린 jpg
(<사진>_slots.jpg) 가 옆에 있으면 그것을 쓴다. 멈춘 단계에 맞는 사진만 고른다 (select).
AI 서버가 이 경로의 사진을 읽어 Ollama 에는 줄인 사진으로 붙이고, Claude Code 에는 Read 로 보게 한다.
"""
from __future__ import annotations

from pathlib import Path

MAX_IMAGES = 3
MAX_WIDTH = 768        # Ollama 에 그대로 붙는다 (사진 크기가 곧 컨텍스트 사용량). AI 서버는 줄이지 않는다


def _caption(v: dict) -> str:
    d = v.get("detail") or {}
    parts = [f"t={v.get('t')}s", v.get("kind", ""), str(v.get("result", ""))]
    if v.get("item"):
        parts.append(f"재료 {v['item']}")
    if d.get("grip_rz") is not None:
        parts.append(f"그리퍼 rz {d['grip_rz']}")
    if v.get("cause_code"):
        parts.append(f"원인코드 {v['cause_code']}")
    return " · ".join(p for p in parts if p)


def _to_jpg(src: Path, dst: Path) -> bool:
    try:
        import cv2
        import numpy as np
    except ImportError:
        return False
    if src.suffix == ".jpg":
        img = cv2.imread(str(src))
    else:
        try:
            img = np.load(src)["color"]
        except (OSError, KeyError, ValueError):
            return False
    if img is None:
        return False
    if img.shape[1] > MAX_WIDTH:
        img = cv2.resize(img, (MAX_WIDTH, int(img.shape[0] * MAX_WIDTH / img.shape[1])), interpolation=cv2.INTER_AREA)
    return bool(cv2.imwrite(str(dst), img, [cv2.IMWRITE_JPEG_QUALITY, 85]))


PLACE_STEPS = {"place", "release", "carry"}
PICK_STEPS = {"approach", "grasp", "orient", "pick", "look"}


def _final_views(vision: list[dict], item: str | None) -> list[dict]:
    """그 재료에 대해 마지막으로 고른 방향의 확인 사진만. 두 방향을 본 뒤 버린 방향(face pattern) 사진은 뺀다.
    2026-11-29 대조 시험: 이미 버린 무늬 정면 사진을 같이 보냈더니 LLM 이 그것을 근거로 FACE_MISJUDGED 를 확신했다."""
    rows = [v for v in vision if v.get("item") == item and v.get("kind") in ("face", "orient")]
    plain = [v for v in rows if v.get("kind") == "face" and v.get("result") == "plain"]
    if plain:
        rz = (plain[-1].get("detail") or {}).get("grip_rz")
        same = [v for v in rows if abs(float((v.get("detail") or {}).get("grip_rz", 999)) - float(rz)) < 0.5]
        return same[-2:]
    return [v for v in rows if v.get("kind") == "orient"][-1:]   # 정면 판단 전 실행: 마지막 확인 사진


def select(vision: list[dict], step: str | None, item: str | None) -> list[dict]:
    """멈춘 단계에 맞는 사진: 놓다 멈춤 → 키트박스, 잡다 멈춤 → 고른 방향의 확인 사진 + 그 재료 스캔,
    찾다 멈춤 → 그 재료 스캔, 그 밖 → 최근 사진."""
    rows = [v for v in vision if (v.get("detail") or {}).get("photo")]
    kitbox = [v for v in rows if v.get("kind") == "kitbox"]
    scans = [v for v in rows if v.get("kind") == "tray_scan" and v.get("item") == item]
    if step in PLACE_STEPS:
        return kitbox[-2:]
    if step in PICK_STEPS:
        return [v for v in _final_views(rows, item) if v in rows] + scans[-1:]
    if step in ("scan", None) and scans:
        return scans[-1:]
    return rows[-2:]


def stop_point(summary: dict) -> tuple[str | None, str | None]:
    """멈춘 단계와 재료. 이동 중 멈춤이면 그 단계, 아니면 멈춘 원인 코드로 단계를 정한다."""
    o = summary.get("outcome") or {}
    st = o.get("motion_stopped_midway") or {}
    fails = [f for f in summary.get("failures") or [] if f.get("item")]
    item = st.get("item") or (fails[-1]["item"] if fails else None)
    if st.get("step"):
        return st["step"], item
    code = str(o.get("stopped_by") or "")
    for prefix, step in (("VISION_", "scan"), ("FACE_", "orient"), ("ORIENT_", "orient"), ("KITBOX_", "place"),
                         ("LIMO_", "place"), ("GRIP", "grasp"), ("GRASP_", "grasp")):
        if code.startswith(prefix):
            return step, item
    return (fails[-1]["step"] if fails else None), item


def collect(run_dir: Path, vision: list[dict], focus_item: str | None = None, step: str | None = None) -> list[dict]:
    """증거 사진을 만들고 [{path, caption}] 를 돌려준다. 사진이 없으면 빈 목록."""
    chosen = select(vision, step, focus_item)[:MAX_IMAGES]
    out_dir = run_dir / "evidence"
    if out_dir.exists():       # 다시 분석할 때 예전 사진이 섞이지 않게
        for old in [*out_dir.glob("*.jpg"), *out_dir.glob("evidence.json")]:
            old.unlink()
    out = []
    for v in chosen:
        photo = Path(v["detail"]["photo"])
        drawn = photo.with_name(photo.stem + "_slots.jpg")
        src = drawn if drawn.exists() else photo
        if not src.exists():
            continue
        out_dir.mkdir(exist_ok=True)
        dst = out_dir / f"{len(out) + 1:02d}_{v.get('kind', 'photo')}_{v.get('item') or 'none'}.jpg"
        if _to_jpg(src, dst):
            out.append({"path": str(dst.resolve()), "caption": _caption(v)})
    if out_dir.exists():   # 사진 설명 (AI 서버가 분석 결과 없이도 대시보드에 보여 준다)
        import json
        (out_dir / "evidence.json").write_text(json.dumps([{"file": Path(e["path"]).name, "caption": e["caption"]}
                                                           for e in out], ensure_ascii=False, indent=1), encoding="utf-8")
    return out
