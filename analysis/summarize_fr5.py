"""FR5 실행 로그(fr5_reader.Fr5Log)를 몇 KB짜리 요약 dict 로 줄인다.

LIMO 요약(summarize.py)과 같은 역할이다. 판정은 LLM 이 하고, 여기서는 수치를 모으고
규칙 기반 예비 플래그(anomalies)만 단다. 기준값은 아래 상수와 prompts/fr5_cause.md 가 같아야 한다.
"""
from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict

from analysis.fr5_reader import Fr5Log

# 정상 기준 (prompts/fr5_cause.md 와 맞춘다)
CARD_MIN_INLIERS = 25         # card_id.py MIN_INLIERS
CARD_MIN_PX = 300             # 카드가 화면에서 이보다 작으면 특징점이 모자라다
TRAY_MIN_CONF = 0.6           # 트레이 인식 신뢰도
RESCAN_SHIFT_MM = 3.0         # 다시 인식한 위치가 이보다 달라지면 첫 인식이 어긋났던 것
GRIP_DEPTH_MIN_MM = 8.0       # 과일 윗면에서 손가락 아래 끝까지 잡은 깊이
CARRY_VEL_MAX = 40            # 과일을 잡고 옮길 때 속도(%)
PLACE_ERR_MAX_MM = 3.0        # 놓는 자리 목표와 실제 차이
HOLDING_STATE = 2             # 그리퍼 상태: 물체 잡음
MAX_FAILURES = 10             # 요약에 넣는 실패 줄 수


def _r(v, n=2):
    return None if v is None else round(v, n)


def _interval(e: dict) -> tuple[float, float]:
    return e["t"] - e.get("duration_s", 0.0), e["t"]


def _event_at(events: list[dict], t: float, steps: set[str] | None = None) -> dict | None:
    for e in events:
        if steps and e.get("step") not in steps:
            continue
        a, b = _interval(e)
        if a - 1e-6 <= t <= b + 1e-6:
            return e
    return None


def summarize_vision(vision: list[dict]) -> dict:
    by_kind = defaultdict(list)
    for v in vision:
        by_kind[v.get("kind")].append(v)
    out: dict = {}

    cards = by_kind.get("card", [])
    if cards:
        ok = [c for c in cards if (c.get("result") or {}).get("card_id")]
        best = max(cards, key=lambda c: (c.get("detail") or {}).get("inliers", 0))
        d = best.get("detail") or {}
        out["card"] = {
            "attempts": len(cards),
            "recognized": bool(ok),
            "card_id": ok[-1]["result"]["card_id"] if ok else None,
            "best_inliers": d.get("inliers"),
            "runner_up_inliers": d.get("runner_up_inliers"),
            "card_px": d.get("card_px"),
            "camera_height_mm": d.get("camera_height_mm"),
            "sharpness": d.get("sharpness"),
            "avg_latency_s": _r(statistics.mean(c.get("latency_s", 0) for c in cards)),
        }

    trays = by_kind.get("tray", [])
    if trays:
        first = (trays[0].get("result") or {}).get("items", [])
        confs = [i["conf"] for t in trays for i in (t.get("result") or {}).get("items", []) if "conf" in i]
        low = [{"fruit": i["fruit"], "conf": i["conf"]} for i in first if i.get("conf", 1) < TRAY_MIN_CONF]
        rescans = []
        for t in trays[1:]:
            d = t.get("detail") or {}
            if "rescan_for" in d:
                items = (t.get("result") or {}).get("items", [])
                rescans.append({"t": t["t"], "fruit": d["rescan_for"],
                                "moved_from_previous_mm": d.get("moved_from_previous_mm"),
                                "conf": items[0].get("conf") if items else None})
        out["tray"] = {
            "scans": len(trays),
            "items_seen_first_scan": len(first),
            "items_expected": (trays[0].get("detail") or {}).get("expected"),
            "min_conf": _r(min(confs)) if confs else None,
            "median_conf": _r(statistics.median(confs)) if confs else None,
            "low_conf_items": low,
            "rescans": rescans,
        }

    boxes = by_kind.get("box", [])
    if boxes:
        out["box"] = {"scans": len(boxes),
                      "found": sum(1 for b in boxes if not b.get("cause_code")),
                      "min_score": _r(min((b.get("score") or 0) for b in boxes))}

    codes = Counter(v["cause_code"] for v in vision if v.get("cause_code"))
    if codes:
        out["vision_cause_codes"] = dict(codes)
    return out


def summarize_steps(events: list[dict]) -> dict:
    by_step = defaultdict(list)
    for e in events:
        if e.get("step") in ("task_start", "task_end"):
            continue
        by_step[e["step"]].append(e)
    return {
        step: {"count": len(es), "fail": sum(1 for e in es if e.get("result") == "fail"),
               "avg_s": _r(statistics.mean(e.get("duration_s", 0) for e in es)),
               "max_s": _r(max(e.get("duration_s", 0) for e in es))}
        for step, es in by_step.items()
    }


def summarize_items(events: list[dict], vision: list[dict]) -> list[dict]:
    """과일(사이클, 칸)마다 한 줄: 시도 횟수, 결과, 잡은 깊이, 운반 속도, 놓은 오차 등."""
    tray_conf = {}
    for v in vision:
        if v.get("kind") == "tray":
            for i in (v.get("result") or {}).get("items", []):
                tray_conf.setdefault(i["fruit"], i.get("conf"))  # 첫 인식 신뢰도
    rows: dict[tuple, dict] = {}
    for e in events:
        if "item" not in e or e.get("step") in ("move",):
            continue
        key = (e.get("cycle"), e.get("slot"), e["item"])
        row = rows.setdefault(key, {"cycle": key[0], "slot": key[1], "item": key[2], "attempts": 0,
                                    "result": "unfinished", "tray_conf_first": tray_conf.get(key[2])})
        d = e.get("detail") or {}
        step = e["step"]
        if step == "approach":
            row["attempts"] = max(row["attempts"], e.get("attempt", 1))
        elif step == "grasp":
            row["grip_depth_mm"] = d.get("grip_depth_mm")
            if "item_height_mm" in d:
                row["item_height_mm"] = d["item_height_mm"]
            row["gripper_pos_closed"] = d.get("gripper_pos", d.get("gripper_pos_closed"))
        elif step == "carry":
            row["carry_vel"] = e.get("vel")
            row["carry_s"] = e.get("duration_s")
        elif step == "place":
            row["place_err_mm"] = d.get("place_err_mm")
        elif step == "release" and e.get("result") == "ok":
            row["result"] = "placed"
        if e.get("result") == "fail":
            row["result"] = f"fail:{step}"
    # 재시도 끝에 성공했으면 placed
    return list(rows.values())


def summarize_gripper(samples: list[dict], events: list[dict]) -> dict:
    """그리퍼가 '잡음' 상태였다가 놓기(release) 단계가 아닌데 풀린 순간을 찾는다."""
    lost = []
    for prev, cur in zip(samples, samples[1:]):
        if prev.get("gripper_state") == HOLDING_STATE and cur.get("gripper_state") != HOLDING_STATE:
            if _event_at(events, cur["t"], {"release"}) or _event_at(events, prev["t"], {"release"}):
                continue
            e = _event_at(events, cur["t"]) or {}
            lost.append({"t": cur["t"], "step": e.get("step"), "item": e.get("item"),
                         "gripper_pos_before": prev.get("gripper_pos"),
                         "gripper_pos_after": cur.get("gripper_pos")})
    return {"holding_lost": lost}


def summarize_motion(samples: list[dict], events: list[dict]) -> dict:
    by_step: dict[str, float] = defaultdict(float)
    overall = 0.0
    for a, b in zip(samples, samples[1:]):
        dt = b["t"] - a["t"]
        if dt <= 0 or "tcp" not in a or "tcp" not in b:
            continue
        v = math.dist(a["tcp"][:3], b["tcp"][:3]) / dt
        overall = max(overall, v)
        e = _event_at(events, (a["t"] + b["t"]) / 2)
        if e:
            by_step[e["step"]] = max(by_step[e["step"]], v)
    errors = Counter(s.get("error_code", 0) for s in samples)
    return {
        "max_tcp_speed_mm_s": _r(overall, 1),
        "max_tcp_speed_by_step_mm_s": {k: _r(v, 1) for k, v in by_step.items()},
        "controller_error_codes_seen": {str(k): n for k, n in errors.items()},
    }


def build_anomalies(s: dict) -> list[dict]:
    """간단한 규칙 기반 예비 플래그. LLM 이 참고하는 근거다 (판정은 LLM 이 한다)."""
    out = []
    o = s.get("outcome", {})
    if o.get("status") != "done":
        out.append({"metric": "fr5.task.not_done", "value": o.get("status")})
    codes = Counter(f["cause_code"] for f in s.get("failures", []) if f.get("cause_code"))
    if codes:
        out.append({"metric": "fr5.failures", "value": dict(codes)})
    card = s.get("vision", {}).get("card")
    if card:
        if not card.get("recognized"):
            out.append({"metric": "fr5.vision.card_unrecognized", "value": card.get("best_inliers")})
        if (card.get("card_px") or CARD_MIN_PX) < CARD_MIN_PX:
            out.append({"metric": "fr5.vision.card_small", "value": card.get("card_px")})
    tray = s.get("vision", {}).get("tray")
    if tray:
        if tray.get("low_conf_items"):
            out.append({"metric": "fr5.vision.tray_low_confidence", "value": tray["low_conf_items"]})
        shifted = [r for r in tray.get("rescans", []) if (r.get("moved_from_previous_mm") or 0) > RESCAN_SHIFT_MM]
        if shifted:
            out.append({"metric": "fr5.vision.tray_position_shift", "value": shifted})
    if s.get("gripper", {}).get("holding_lost"):
        out.append({"metric": "fr5.gripper.holding_lost", "value": len(s["gripper"]["holding_lost"])})
    items = s.get("items", [])
    shallow = [i["item"] for i in items if (i.get("grip_depth_mm") or 99) < GRIP_DEPTH_MIN_MM]
    if shallow:
        out.append({"metric": "fr5.grip.shallow", "value": shallow})
    fast = [i["item"] for i in items if (i.get("carry_vel") or 0) > CARRY_VEL_MAX]
    if fast:
        out.append({"metric": "fr5.carry.fast", "value": fast})
    bad_place = [i["item"] for i in items if (i.get("place_err_mm") or 0) > PLACE_ERR_MAX_MM]
    if bad_place:
        out.append({"metric": "fr5.place.error", "value": bad_place})
    ctrl = s.get("motion", {}).get("controller_error_codes_seen", {})
    if any(k != "0" for k in ctrl):
        out.append({"metric": "fr5.controller.error_code", "value": ctrl})
    if s.get("log", {}).get("bad_lines"):
        out.append({"metric": "fr5.log.bad_lines", "value": s["log"]["bad_lines"]})
    return out


def summarize_fr5(log: Fr5Log, run_name: str) -> dict:
    ev = log.events
    end = next((e for e in reversed(ev) if e.get("step") == "task_end"), None)
    end_d = (end or {}).get("detail") or {}
    placed = sum(1 for e in ev if e.get("step") == "release" and e.get("result") == "ok")
    duration = max([r.get("t", 0.0) for r in ev + log.samples + log.vision], default=0.0)
    fails = [e for e in ev if e.get("result") == "fail" and e.get("step") != "task_end"]
    summary = {
        "run": run_name,
        "robot": "fr5",
        "task": log.meta.get("task"),
        "scenario": log.meta.get("scenario"),
        "duration_s": _r(duration),
        "outcome": {
            "status": end_d.get("status", "unfinished" if end is None else "unknown"),
            "items_placed": placed,
            "items_planned": log.meta.get("planned_items"),
            "stopped_by": (end or {}).get("cause_code"),
        },
        "vision": summarize_vision(log.vision),
        "steps": summarize_steps(ev),
        "items": summarize_items(ev, log.vision),
        "failures": [
            {k: e.get(k) for k in ("t", "cycle", "slot", "item", "step", "attempt", "vel", "cause_code", "detail")}
            for e in fails[:MAX_FAILURES]
        ],
        "gripper": summarize_gripper(log.samples, ev),
        "motion": summarize_motion(log.samples, ev),
        "log": {"events": len(ev), "samples": len(log.samples), "vision": len(log.vision),
                "bad_lines": log.bad_lines},
    }
    summary["anomalies"] = build_anomalies(summary)
    return summary


if __name__ == "__main__":
    import json
    import sys

    from analysis.fr5_reader import read_fr5_log

    run = sys.argv[1].rstrip("/")
    print(json.dumps(summarize_fr5(read_fr5_log(run), run.split("/")[-1]), indent=2, ensure_ascii=False))
