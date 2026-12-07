"""FR5 실행 로그(fr5_reader.Fr5Log)를 몇 KB짜리 요약 dict 로 줄인다.

LIMO 요약(summarize.py)과 같은 역할이다. 판정은 LLM 이 하고, 여기서는 수치를 모으고
규칙 기반 예비 플래그(anomalies)만 단다. 기준값은 아래 상수와 prompts/fr5_cause.md 가 같아야 한다.
"""
from __future__ import annotations

import datetime as dt
import math
import re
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
IDLE_GAP_S = 60.0             # 기록 사이가 이보다 길면 대기·사람 작업 시간으로 본다
PHOTO_MATCH_S = 180.0         # kitbox 사진 폴더 시각이 기록 시각과 이 안이면 실제 놓기 때 찍은 것
CONTINUE_WITHIN_S = 300.0     # 그리퍼 위치 불일치 뒤 이 안에 다음 동작이 성공하면 확인 안 된 경고로 본다
GRIPPER_STATE_FIXED = 2       # meta.log_version 이 이 이상이어야 실제 로그의 samples.gripper_state 를 믿는다
EMPTY_CLOSED_POS = 2          # 잡고 있던 그리퍼 위치가 이 아래로 가면 물체가 빠진 것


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


# ---- 실제 로그 정리: 사람 메모, 오프라인 사진, 믿을 수 없는 그리퍼 기록 ----

def _note_text(e: dict) -> str:
    return str((e.get("detail") or {}).get("text", ""))


def superseded_notes(events: list[dict]) -> set[int]:
    """나중 메모가 정정한 앞 메모(인덱스). detail.corrects 가 그 원인 코드이거나,
    "정정" 으로 시작하는 메모가 앞 메모의 원인 코드를 적었으면 정정으로 본다."""
    out: set[int] = set()
    for i, e in enumerate(events):
        if e.get("step") != "note":
            continue
        corrects = (e.get("detail") or {}).get("corrects")
        text = _note_text(e)
        for j in range(i):
            p = events[j]
            code = p.get("cause_code")
            if p.get("step") != "note" or not code:
                continue
            if corrects == code or (text.startswith("정정") and code in text):
                out.add(j)
    return out


def human_notes(events: list[dict], superseded: set[int]) -> list[dict]:
    return [{"t": e["t"], "item": e.get("item"), "slot": e.get("slot"), "cause_code": e.get("cause_code"),
             "text": _note_text(e), **({"superseded": True} if i in superseded else {})}
            for i, e in enumerate(events) if e.get("step") == "note"]


_PHOTO_TIME = re.compile(r"place_(\d{8}_\d{6})/")


def offline_vision_rows(vision: list[dict], meta: dict) -> set[int]:
    """kitbox 기록 중 실제 놓기 때 찍지 않은 것(예전 사진으로 돌린 시험). 사진 폴더 place_<시각> 이
    그 기록 시각과 PHOTO_MATCH_S 안일 때만 실제로 본다. 사진 경로가 없으면 그대로 둔다."""
    t0 = meta.get("started_epoch")
    out = set()
    for i, v in enumerate(vision):
        photo = (v.get("detail") or {}).get("photo")
        if v.get("kind") != "kitbox" or not photo or t0 is None:
            continue
        m = _PHOTO_TIME.search(str(photo))
        if not m:
            out.add(i)
            continue
        taken = dt.datetime.strptime(m.group(1), "%Y%m%d_%H%M%S").timestamp()
        if abs(t0 + v["t"] - taken) > PHOTO_MATCH_S:
            out.add(i)
    return out


def unconfirmed_gripper_fails(events: list[dict]) -> set[int]:
    """GRIPPER_POS_MISMATCH 인데 작업이 멈추지 않고 다음 동작이 바로 성공한 것(인덱스).
    위치를 너무 일찍 읽어 생기는 오판일 수 있어 실패로 세지 않고 경고로 둔다."""
    out = set()
    for i, e in enumerate(events):
        if e.get("cause_code") != "GRIPPER_POS_MISMATCH" or e.get("result") != "fail":
            continue
        nxt = next((n for n in events[i + 1:] if n.get("step") not in ("note", "task_end")), None)
        if nxt and nxt.get("result") == "ok" and nxt["t"] - e["t"] <= CONTINUE_WITHIN_S:
            out.add(i)
    return out


def gripper_state_trusted(meta: dict) -> bool:
    """2026-11-28 까지의 실제 로그는 samples.gripper_state 의 1·2 가 뒤바뀌어 있었다."""
    return meta.get("source") != "real" or (meta.get("log_version") or 1) >= GRIPPER_STATE_FIXED


def summarize_timing(events: list[dict], vision: list[dict]) -> dict:
    """로봇이 실제로 움직인 시간과, 기록이 IDLE_GAP_S 넘게 끊긴 시간(대기·사람 작업)."""
    active = sum(e.get("duration_s", 0.0) for e in events if e.get("step") not in ("note", "task_start", "task_end"))
    ts = sorted(r["t"] for r in events + vision)
    gaps = [b - a for a, b in zip(ts, ts[1:]) if b - a > IDLE_GAP_S]
    return {"arm_active_s": _r(active, 1), "idle_gaps": len(gaps), "idle_total_s": _r(sum(gaps), 1),
            "longest_idle_s": _r(max(gaps), 1) if gaps else 0}


def summarize_vision(vision: list[dict]) -> dict:
    by_kind = defaultdict(list)
    for v in vision:
        by_kind[v.get("kind")].append(v)
    out: dict = {}

    cards = by_kind.get("card", [])
    if cards and any(isinstance(c.get("result"), str) for c in cards):
        # 실제 기록 (run_kitting.read_card_cycle): result "read" | "not_read", 카드·꼬치 재료는 detail 에
        ok = [c for c in cards if c.get("result") == "read"]
        d = (ok[-1] if ok else cards[-1]).get("detail") or {}
        out["card"] = {"attempts": len(cards), "recognized": bool(ok), "card_id": d.get("card_id"),
                       "skewer": d.get("skewer"), "fruits": d.get("fruits"), "other_fruits": d.get("other_fruits"),
                       "method": d.get("method"), "confidence": ok[-1].get("score") if ok else None,
                       "fail_reason": None if ok else d.get("reason"),
                       "avg_latency_s": _r(statistics.mean(c.get("latency_s", 0) for c in cards))}
        cards = []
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

    fails = []
    for v in by_kind.get("tray_scan", []):
        # 못 찾았거나 색이 애매했던 스캔: 찾던 재료와 그 재료에 가까웠던 덩어리 (1·2등 색 거리) 를 남긴다.
        # 2026-11-29: 스타푸르트가 "키위 9.1 / 스타푸르트 9.6" 으로 빠졌는데 요약에 횟수만 있어 LLM 이 원인을 못 봤다.
        if v.get("result") == "found" and not v.get("cause_code"):
            continue
        d = v.get("detail") or {}
        target = v.get("item")
        items = d.get("items") or []
        sure = sorted({i.get("fruit") for i in items if i.get("status") == "ok" and i.get("fruit")})
        near = [{k: i.get(k) for k in ("xy", "status", "best", "color_dist", "second", "second_dist", "hole")}
                for i in items if target and target in (i.get("best"), i.get("second"), i.get("fruit"))]
        fails.append({"t": v.get("t"), "item": target, "result": v.get("result"), "cause_code": v.get("cause_code"),
                      "candidates": d.get("candidates"), "blobs_seen": len(items), "sure_elsewhere": sure,
                      "near_target": near[:4]})
    if fails:
        out["tray_scan_problems"] = fails[-5:]
    faces = by_kind.get("face", [])
    if faces:
        out["face"] = [{"item": f.get("item"), "verdict": f.get("result"), "cause_code": f.get("cause_code"),
                        **{k: (f.get("detail") or {}).get(k) for k in ("grip_rz", "aspect", "edge_len_mm", "edge_pts", "segs")}}
                       for f in faces]
    for kind in ("tray_scan", "tray_look", "orient", "kitbox"):
        rows = by_kind.get(kind, [])
        if rows:
            out[kind] = {"count": len(rows), "results": dict(Counter(str(r.get("result")) for r in rows)),
                         "avg_latency_s": _r(statistics.mean(r.get("latency_s", 0) for r in rows))}
            if kind in ("tray_scan", "tray_look"):  # score = 색 거리 (낮을수록 확실)
                scores = [r["score"] for r in rows if r.get("score") is not None]
                if scores:
                    out[kind]["worst_color_dist"] = _r(max(scores))
            if kind == "orient":
                out[kind]["by_item"] = {r.get("item"): r.get("result") for r in rows if r.get("item")}

    codes = Counter(v["cause_code"] for v in vision if v.get("cause_code"))
    if codes:
        out["vision_cause_codes"] = dict(codes)
    return out


def summarize_steps(events: list[dict], ignore: set[int] = frozenset()) -> dict:
    """단계별 횟수·실패·시간. ignore 의 실패(확인 안 된 경고)는 실패로 세지 않는다."""
    by_step = defaultdict(list)
    for i, e in enumerate(events):
        if e.get("step") in ("task_start", "task_end", "note"):
            continue
        by_step[e["step"]].append(dict(e, result="warning") if i in ignore else e)
    return {
        step: {"count": len(es), "fail": sum(1 for e in es if e.get("result") == "fail"),
               "avg_s": _r(statistics.mean(e.get("duration_s", 0) for e in es)),
               "max_s": _r(max(e.get("duration_s", 0) for e in es))}
        for step, es in by_step.items()
    }


def is_auto_run(meta: dict, events: list[dict]) -> bool:
    """프로그램(run_kitting)이 도구를 부른 자동 실행인지. meta.auto (2026-11-29 부터) 또는 시작 메모로 본다."""
    if meta.get("auto"):
        return True
    start = next((e for e in events if e.get("step") == "task_start"), {})
    return "run_kitting" in str((start.get("detail") or {}).get("note", ""))


def summarize_items(events: list[dict], vision: list[dict], ignore: set[int] = frozenset(),
                    auto: bool = False) -> list[dict]:
    """과일(사이클, 과일)마다 한 줄: 시도 횟수, 결과, 잡은 깊이, 운반 속도, 놓은 칸·높이, 사람 보정 등.
    ignore 는 실패로 세지 않을 이벤트 인덱스(정정된 메모, 확인 안 된 그리퍼 경고)."""
    tray_conf = {}
    for v in vision:
        if v.get("kind") == "tray":
            for i in (v.get("result") or {}).get("items", []):
                tray_conf.setdefault(i["fruit"], i.get("conf"))  # 첫 인식 신뢰도
    rows: dict[tuple, dict] = {}
    hover: dict[tuple, dict] = {}
    for idx, e in enumerate(events):
        if not e.get("item") or e.get("step") in ("move",):
            continue
        key = (e.get("cycle"), e["item"])
        row = rows.setdefault(key, {"cycle": key[0], "slot": None, "item": key[1], "attempts": 0,
                                    "result": "unfinished", "tray_conf_first": tray_conf.get(key[1])})
        if e.get("slot") is not None:
            row["slot"] = e["slot"]
        d = e.get("detail") or {}
        step, action, tgt = e["step"], e.get("action"), e.get("target_tcp")
        if e.get("tool") == "nudge_tool" and not auto:  # 사람이 직접 nudge_tool 로 조금씩 옮긴 것 (자동 실행은 아님)
            row.setdefault("manual_nudges", Counter())[step] += 1
        if step == "pick" and d.get("stage") == "hover":
            row["picks"] = row.get("picks", 0) + 1
            hover[key] = d
        elif step == "approach":
            row["attempts"] = max(row["attempts"], e.get("attempt", 1))
        elif step == "grasp":
            if action == "close":
                row["grasps"] = row.get("grasps", 0) + 1
                row["gripper_pos_closed"] = d.get("final_pos")
            elif action == "MoveL" and tgt and key in hover and row.get("grasps", 0) == row.get("picks", 0) - 1:
                h = hover[key]  # 카메라가 준 hover 자리와 실제로 내려간 자리의 차이 (사람 보정)
                if h.get("xy"):  # 잡으러 내려가는 첫 MoveL. 다시 집었으면 마지막 것이 남는다
                    row["vision_to_grasp_mm"] = [_r(tgt[0] - h["xy"][0], 1), _r(tgt[1] - h["xy"][1], 1)]
                    if h.get("yaw") is not None:
                        row["vision_to_grasp_yaw_deg"] = _r(tgt[5] - h["yaw"], 1)
            row["grip_depth_mm"] = d.get("grip_depth_mm", row.get("grip_depth_mm"))
            if "item_height_mm" in d:
                row["item_height_mm"] = d["item_height_mm"]
            if action is None:
                row["gripper_pos_closed"] = d.get("gripper_pos", d.get("gripper_pos_closed"))
        elif step == "carry":
            row["carry_vel"] = e.get("vel")
            row["carry_s"] = _r(row.get("carry_s", 0) + e.get("duration_s", 0))
        elif step == "place":
            if "place_err_mm" in d:
                row["place_err_mm"] = d["place_err_mm"]
            if tgt:
                row["_last_place_z"] = tgt[2]
                zs = row.setdefault("place_z_mm", [])  # 칸 위 통과 높이(150)보다 낮게 내려간 높이들
                if tgt[2] < 150 and tgt[2] not in zs:
                    zs.append(tgt[2])
        elif step == "release" and e.get("result") == "ok":
            row["result"] = "placed"
            # 놓은 높이: 열기 직전 place 높이. place 기록이 없으면(손으로 맞춤) 열고 올라갈 때의 시작 높이
            if action == "open" and "_last_place_z" in row:
                row.setdefault("release_z_mm", row["_last_place_z"])
            elif action == "MoveL" and "start_tcp" in d:
                row.setdefault("release_z_mm", _r(d["start_tcp"][2], 1))
        if e.get("result") == "fail" and idx not in ignore and row["result"] != "placed":
            row["result"] = f"fail:{step}"
        if e.get("result") == "fail" and idx not in ignore and e.get("cause_code"):
            row.setdefault("fail_codes", []).append(e["cause_code"])
    out = []
    for row in rows.values():
        row.pop("_last_place_z", None)
        if "manual_nudges" in row:
            row["manual_nudges"] = dict(row["manual_nudges"])
        # 재지 않은 값(None)은 뺀다. 남겨 두면 LLM 이 "값이 없다 = 이상" 으로 읽는다 (예: 실제 로그의 grip_depth_mm)
        out.append({k: v for k, v in row.items() if v is not None or k in ("cycle", "slot")})
    return out


def summarize_gripper(samples: list[dict], events: list[dict], trust_state: bool = True) -> dict:
    """잡고 있던 과일이 놓기(release) 단계가 아닌데 빠진 순간을 찾는다.
    trust_state 가 거짓이면(예전 실제 로그) 상태 값 대신 위치로 본다: 무언가를 잡고 닫힌 뒤(close 성공,
    위치 > EMPTY_CLOSED_POS) 다음 열기 전에 위치가 EMPTY_CLOSED_POS 이하로 가면 빠진 것이다."""
    lost = []
    if trust_state:
        for prev, cur in zip(samples, samples[1:]):
            if prev.get("gripper_state") == HOLDING_STATE and cur.get("gripper_state") != HOLDING_STATE:
                if _event_at(events, cur["t"], {"release"}) or _event_at(events, prev["t"], {"release"}):
                    continue
                e = _event_at(events, cur["t"]) or {}
                lost.append({"t": cur["t"], "step": e.get("step"), "item": e.get("item"),
                             "gripper_pos_before": prev.get("gripper_pos"),
                             "gripper_pos_after": cur.get("gripper_pos")})
        return {"holding_lost": lost}
    acts = sorted((e for e in events if e.get("action") in ("open", "close")), key=lambda e: e["t"])
    for i, c in enumerate(acts):
        if c["action"] != "close" or c.get("result") != "ok" or ((c.get("detail") or {}).get("final_pos") or 0) <= EMPTY_CLOSED_POS:
            continue
        until = next((o["t"] - o.get("duration_s", 0) for o in acts[i + 1:] if o["action"] == "open"), float("inf"))
        for s in samples:
            if c["t"] < s["t"] < until and s.get("gripper_pos", 100) <= EMPTY_CLOSED_POS:
                e = _event_at(events, s["t"])
                row = {"t": s["t"], "step": (e or {}).get("step"), "item": c.get("item"),
                       "gripper_pos_before": (c.get("detail") or {}).get("final_pos"),
                       "gripper_pos_after": s.get("gripper_pos")}
                # 도구가 돌지 않을 때 바뀐 것은 사람이 그리퍼를 끄거나 과일을 꺼낸 것이라 넣지 않는다
                # (요약에 남기면 LLM 이 그리퍼 힘 부족으로 읽었다, 2026-11-29)
                if e:
                    lost.append(row)
                break
    return {"holding_lost": lost, "method": "position (gripper_state not trusted in this log version)"}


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
    notes = [n for n in s.get("human_notes", []) if not n.get("superseded")]
    nudged = [i["item"] for i in items if i.get("manual_nudges")]
    # 자동 실행은 끝낼 때 이유를 프로그램이 적으므로 그것만으로는 사람 개입이 아니다
    if notes or nudged or (o.get("reason") and not s.get("auto")):
        out.append({"metric": "fr5.human_intervention",
                    "value": {"notes": len(notes), "items_nudged_by_hand": nudged}})
    offset = [{"item": i["item"], "mm": i["vision_to_grasp_mm"]} for i in items
              if i.get("vision_to_grasp_mm") and math.hypot(*i["vision_to_grasp_mm"]) > RESCAN_SHIFT_MM]
    if offset and not s.get("auto"):   # 자동 실행의 차이는 설정된 보정(FR5_TRAY_PICK_OFFSET)이지 손 보정이 아니다
        out.append({"metric": "fr5.vision.hover_corrected_by_hand", "value": offset})
    if o.get("motion_stopped_midway"):
        out.append({"metric": "fr5.motion_stopped_midway", "value": o["motion_stopped_midway"]})
    if s.get("log", {}).get("bad_lines"):
        out.append({"metric": "fr5.log.bad_lines", "value": s["log"]["bad_lines"]})
    return out


def summarize_fr5(log: Fr5Log, run_name: str) -> dict:
    ev = log.events
    sup = superseded_notes(ev)
    unconfirmed = unconfirmed_gripper_fails(ev)
    offline = offline_vision_rows(log.vision, log.meta)
    vision = [v for i, v in enumerate(log.vision) if i not in offline]
    end = next((e for e in reversed(ev) if e.get("step") == "task_end"), None)
    end_d = (end or {}).get("detail") or {}
    auto = is_auto_run(log.meta, ev)
    items = summarize_items(ev, vision, sup | unconfirmed, auto)
    duration = max([r.get("t", 0.0) for r in ev + log.samples + log.vision], default=0.0)
    fails = [e for i, e in enumerate(ev)
             if e.get("result") == "fail" and e.get("step") != "task_end" and i not in sup | unconfirmed]
    outcome = {
        "status": end_d.get("status", "unfinished" if end is None else "unknown"),
        "items_placed": sum(1 for i in items if i["result"] == "placed"),
        "items_planned": log.meta.get("planned_items"),
        "stopped_by": (end or {}).get("cause_code"),
    }
    if end_d.get("reason"):
        outcome["reason"] = end_d["reason"]  # 사람이 끝낼 때 적은 한 줄 (개입 내용 포함)
    sdk186 = [e for e in ev if e.get("cause_code") == "SDK_ERROR" and (e.get("detail") or {}).get("sdk_code") in (185, 186)]
    if (sdk186 or outcome["stopped_by"] == "MOTION_STOPPED") and outcome["status"] != "done":
        # MoveL/MoveJ 가 185·186 으로 끝나고 멈춘 실행: 사람이 비상정지를 눌렀거나 이동 중 멈춤 (2026-11-28·29 실측 모두 비상정지)
        last = sdk186[-1] if sdk186 else {}
        reason = [e for e in ev if e.get("step") == "note" and (e.get("detail") or {}).get("kind") == "estop_reason"]
        outcome["motion_stopped_midway"] = {"step": last.get("step"), "item": last.get("item"),
                                            "sdk_code": (last.get("detail") or {}).get("sdk_code"),
                                            "estop_reason_by_human": _note_text(reason[-1]) if reason else None,
                                            "note": "사람이 비상정지를 눌렀을 가능성이 크다 (사람 메모가 있으면 그것을 따른다)"}
    summary = {
        "run": run_name,
        "robot": "fr5",
        "task": log.meta.get("task"),
        "scenario": log.meta.get("scenario"),
        "source": log.meta.get("source"),
        "auto": auto,   # 프로그램이 이어서 실행 (사람이 단계마다 도구를 부르지 않음)
        "duration_s": _r(duration),
        "timing": summarize_timing(ev, vision),
        "outcome": outcome,
        "vision": summarize_vision(vision),
        "steps": summarize_steps(ev, unconfirmed),
        "items": items,
        "failures": [
            {k: e.get(k) for k in ("t", "cycle", "slot", "item", "step", "attempt", "vel", "cause_code", "detail")
             if e.get(k) is not None}
            for e in fails[:MAX_FAILURES]
        ],
        "gripper": summarize_gripper(log.samples, ev, gripper_state_trusted(log.meta)),
        "motion": summarize_motion(log.samples, ev),
        "log": {"events": len(ev), "samples": len(log.samples), "vision": len(log.vision),
                "bad_lines": log.bad_lines},
    }
    notes = human_notes(ev, sup)
    if notes:
        summary["human_notes"] = notes
    waits = [e for e in ev if e.get("step") == "wait" and e.get("result") in ("ok", "fail")]
    if waits:
        summary["timing"]["limo_wait"] = [{"result": e.get("result"), "cause_code": e.get("cause_code"),
                                           "waited_s": (e.get("detail") or {}).get("waited_s")} for e in waits]
    anchored = [e.get("detail") or {} for e in ev if e.get("cause_code") == "KITBOX_FIT_ANCHORED"]
    if anchored:
        # 키트박스 칸 찾기가 흔들려 이미 넣은 칸 자리에 맞춰 보정한 양 (run_kitting.anchor_slots)
        summary["kitbox_fit_corrections"] = [{k: a.get(k) for k in ("rot_deg", "max_shift_mm", "anchor_resid_mm", "anchors")}
                                             for a in anchored]
    warnings = [{"t": ev[i]["t"], "item": ev[i].get("item"), "step": ev[i]["step"], "cause_code": ev[i]["cause_code"],
                 "why_not_failure": "작업이 멈추지 않고 다음 동작이 바로 성공함 (위치를 일찍 읽은 오판일 수 있음)"}
                for i in sorted(unconfirmed)]
    if warnings:
        summary["warnings"] = warnings
    ignored = {}
    if offline:
        ignored["offline_kitbox_rows"] = len(offline)
    if sup:
        ignored["superseded_notes"] = len(sup)
    if ignored:
        summary["log"]["ignored"] = ignored
    summary["anomalies"] = build_anomalies(summary)
    return summary


if __name__ == "__main__":
    import json
    import sys

    from analysis.fr5_reader import read_fr5_log

    run = sys.argv[1].rstrip("/")
    print(json.dumps(summarize_fr5(read_fr5_log(run), run.split("/")[-1]), indent=2, ensure_ascii=False))
