"""FR5 키팅 가짜 실행 로그를 만든다. 실제 로봇 없이 요약 → 프롬프트 → Ollama 분석 흐름을 시험하는 용도다.

로그 형식 (runs/<run>/fr5_log/, 실제 기록기도 이 형식을 쓴다. 시간 t 는 실행 시작 기준 초):
    meta.json      실행 정보: schema, log_version(실제 기록기의 판, 없으면 1), run_id, task(kitting/packing/skewer),
                   scenario, host, git_commit, started_at, started_epoch, box, tool, source(real/fake)
    events.jsonl   팔 단계 한 줄씩: t(끝난 시각), duration_s, cycle, step, item, slot, attempt,
                   target_tcp, actual_tcp([x,y,z,rx,ry,rz] mm·deg), vel(%), result(ok/fail),
                   cause_code(실패일 때 로봇이 본 증상), detail(단계별 값)
                   step: task_start, task_end, move, approach, grasp, carry, place, release, limo_wait
                   (실제 기록에는 scan, look, pick, orient, gripper, note 도 있다. note 는 사람 메모:
                    detail.text, detail.by="human", detail.corrects=앞 메모를 정정할 때 그 원인 코드)
    samples.jsonl  상태 표본(실제는 약 10 Hz, 가짜는 2 Hz): t, joints(6, deg), tcp(6), gripper_pos(%, 100=열림),
                   gripper_state(0 이동 중, 1 도착, 2 물체 잡음, 3 물체 없이 닫힘), error_code(컨트롤러)
                   실제 기록은 gripper_raw(SDK gripper_motiondone 원래 값)도 남긴다. log_version 1 의 실제 기록은
                   gripper_state 의 1·2 가 뒤바뀌어 있어 분석에서 상태 값을 쓰지 않는다.
    vision.jsonl   카메라 인식 한 줄씩: t, kind(card/tray/box), result, score, latency_s, cause_code, detail
                   (실제 기록의 kind: tray_scan, tray_look, orient, kitbox)

가짜 실행 4개 (정답 원인은 samples/fr5_expected.json 에만 적는다. 폴더 이름에는 넣지 않는다):
    fr5_sample_01  정상: 카드 인식 → 사이클 1, 2 모두 5칸 성공
    fr5_sample_02  트레이 인식 위치 오차: 오렌지 신뢰도가 낮고 위치가 7 mm 어긋나 빈손으로 닫힘 → 다시 인식 후 성공
    fr5_sample_03  카드 인식 실패: 카메라가 멀고(약 600 mm) 카드가 작게(약 180 px) 보여 3회 모두 모름 → 작업 중단
    fr5_sample_04  운반 중 놓침: 파인애플을 얕게(5 mm) 잡고 빠른 속도(60 %)로 옮기다 떨어뜨림

사용법:
    python3 -m analysis.fake_fr5_log                 # analysis/samples/fr5_sample_0N/ 에 만든다
    python3 -m analysis.fake_fr5_log runs            # 다른 폴더에 만든다
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

SAMPLE_HZ = 2.0
FRUITS = ["strawberry", "watermelon", "dragonfruit", "blueberry", "lemon",
          "grape", "orange", "pineapple", "kiwi", "starfruit"]
# 카드 card_10_b 의 두 꼬치 (ros/vision/cards/card_orders.json)
CARD_ID = "card_10_b"
FIRST = ["kiwi", "pineapple", "blueberry", "dragonfruit", "strawberry"]
SECOND = ["starfruit", "orange", "watermelon", "grape", "lemon"]
ROUND = {"strawberry", "watermelon", "blueberry", "lemon", "grape", "kiwi"}
HEIGHT_MM = {"orange": 22, "pineapple": 25}  # 나머지는 약 30 mm

HOME = [0.0, -90.0, 90.0, -90.0, -90.0, 0.0]
CARD_TCP = [-600.0, 150.0, 330.0, -179.9, 0.0, 90.0]
TRAY_SCAN_TCP = [-700.0, -50.0, 380.0, -179.9, 0.0, 90.0]
BOX_SCAN_TCP = [-520.0, 300.0, 350.0, -179.9, 0.0, 0.0]
BOX_SLOT0 = (-560.0, 300.0)  # 초록 끝 첫 칸 중심
SLOT_PITCH_MM = 42.0
WALL_TOP_Z = 15.0


class FakeRun:
    def __init__(self, seed: int, task_tcp=CARD_TCP):
        self.rng = random.Random(seed)
        self.t = 0.0
        self.tcp = list(TRAY_SCAN_TCP)
        self.joints = list(HOME)
        self.gpos, self.gstate = 100.0, 1
        self.events: list[dict] = []
        self.samples: list[dict] = []
        self.vision: list[dict] = []
        self._next_sample = 0.0

    # ---- 시간과 상태 표본 ----
    def _advance(self, dt: float, to_tcp=None, gripper=None, drop_at: float | None = None):
        """dt 초 동안 tcp 를 to_tcp 로 직선 이동하며 표본을 남긴다. drop_at 은 구간 안 비율(0~1)."""
        start, end = list(self.tcp), list(to_tcp or self.tcp)
        t0 = self.t
        while self._next_sample <= t0 + dt:
            a = min(1.0, (self._next_sample - t0) / dt) if dt > 0 else 1.0
            a = max(0.0, a)
            # 부드러운 가감속
            s = a * a * (3 - 2 * a)
            tcp = [round(p + (q - p) * s + self.rng.gauss(0, 0.05), 2) for p, q in zip(start, end)]
            if drop_at is not None and a >= drop_at:
                self.gpos, self.gstate = 0.0, 3
            moving = 0.0 < a < 1.0 and start != end
            joints = [round(j + (tcp[0] - TRAY_SCAN_TCP[0]) * 0.05 * (i % 3 - 1), 2) for i, j in enumerate(HOME)]
            self.samples.append({
                "t": round(self._next_sample, 2), "joints": joints, "tcp": tcp,
                "gripper_pos": round(self.gpos, 1),
                "gripper_state": self.gstate if self.gstate in (2, 3) else (0 if moving else 1),
                "error_code": 0,
            })
            self._next_sample += 1.0 / SAMPLE_HZ
        self.t = t0 + dt
        self.tcp = end
        if gripper is not None:
            self.gpos, self.gstate = gripper

    def event(self, step: str, dur: float, *, to_tcp=None, gripper=None, drop_at=None, result="ok",
              cause=None, vel=30, **kw):
        target = list(to_tcp) if to_tcp else None
        self._advance(dur, to_tcp, gripper, drop_at)
        e = {"t": round(self.t, 2), "duration_s": round(dur, 2), "step": step, "vel": vel,
             "result": result, "cause_code": cause}
        if target:
            e["target_tcp"] = [round(v, 1) for v in target]
            e["actual_tcp"] = [round(v, 1) for v in self.tcp]
        e.update({k: v for k, v in kw.items() if k != "detail"})
        e["detail"] = kw.get("detail", {})
        self.events.append(e)
        return e

    def see(self, kind: str, latency: float, result: dict, score: float | None, cause=None, detail=None):
        self._advance(latency)
        self.vision.append({"t": round(self.t, 2), "kind": kind, "result": result, "score": score,
                            "latency_s": latency, "cause_code": cause, "detail": detail or {}})

    # ---- 작업 단위 ----
    def read_card(self, *, ok=True, height_mm=330, card_px=420):
        self.event("move", 2.6, to_tcp=CARD_TCP[:2] + [height_mm] + CARD_TCP[3:], pose="card")
        tries = 3
        for i in range(tries):
            if ok:
                inl, runner = self.rng.randint(70, 95), self.rng.randint(18, 30)
                self.see("card", round(self.rng.uniform(0.45, 0.6), 2),
                         {"card_id": CARD_ID, "first": FIRST, "second": SECOND}, inl,
                         detail={"inliers": inl, "runner_up_inliers": runner, "card_px": card_px,
                                 "camera_height_mm": height_mm, "frames": 5})
            else:
                inl = self.rng.randint(4, 10)
                self.see("card", round(self.rng.uniform(0.45, 0.6), 2), {"card_id": None}, inl,
                         cause="CARD_UNKNOWN",
                         detail={"inliers": inl, "runner_up_inliers": self.rng.randint(2, inl),
                                 "card_px": card_px + self.rng.randint(-15, 15),
                                 "camera_height_mm": height_mm, "frames": 5,
                                 "sharpness": round(self.rng.uniform(18, 35), 1)})
        return ok

    def scan_tray(self, items: list[str], low_conf: dict | None = None):
        """트레이 인식. low_conf = {과일: (신뢰도, 오차 mm)} 이면 그 과일 위치가 어긋나 보인다."""
        self.event("move", 2.8, to_tcp=TRAY_SCAN_TCP, pose="scan_tray")
        dets = []
        for k, f in enumerate(items):
            x, y = -760.0 + 45 * (k % 4) + self.rng.uniform(-8, 8), -160.0 + 50 * (k // 4) + self.rng.uniform(-8, 8)
            conf = round(self.rng.uniform(0.82, 0.97), 2)
            if low_conf and f in low_conf:
                conf = low_conf[f][0]
            dets.append({"fruit": f, "x": round(x, 1), "y": round(y, 1),
                         "yaw_deg": round(self.rng.uniform(-90, 90), 1), "conf": conf})
        self.see("tray", 0.32, {"items": dets}, round(min(d["conf"] for d in dets), 2),
                 detail={"camera_height_mm": TRAY_SCAN_TCP[2], "model": "yolo_fruit10", "expected": len(items)})
        return {d["fruit"]: d for d in dets}

    def scan_box(self, cycle: int):
        self.event("move", 2.5, to_tcp=BOX_SCAN_TCP, pose="scan_box", cycle=cycle)
        self.see("box", 0.21, {"box": "box1", "x": BOX_SLOT0[0], "y": BOX_SLOT0[1], "yaw_deg": 0.4,
                               "green_end": True, "red_end": True}, 0.93,
                 detail={"camera_height_mm": BOX_SCAN_TCP[2], "slots": 5})

    def pick_place(self, cycle: int, slot: int, fruit: str, det: dict, *, attempt=1, true_offset_mm=0.0,
                   grip_depth=None, carry_vel=30, drop=False):
        """반환: 'ok' | 'grasp_fail' | 'drop'."""
        common = {"cycle": cycle, "slot": slot, "item": fruit, "attempt": attempt}
        hover = [det["x"], det["y"], 40.0, -179.9, 0.0, det["yaw_deg"]]
        self.event("approach", 2.4 + self.rng.uniform(-0.2, 0.3), to_tcp=hover, **common)
        h = HEIGHT_MM.get(fruit, 30)
        depth = grip_depth if grip_depth is not None else min(12, h - 8)
        grasp_z = h - depth
        width = 30 if fruit in ROUND else 25
        if true_offset_mm > 4:  # 인식 위치가 어긋나 손가락 사이에 과일이 없다
            self.event("grasp", 2.1, to_tcp=hover[:2] + [grasp_z] + hover[3:], gripper=(100.0, 1),
                       result="fail", cause="GRASP_EMPTY", vel=20,
                       detail={"gripper_pos_closed": 1.0, "gripper_state": 3, "grip_depth_mm": depth,
                               "expected_width_mm": width},
                       **common)
            self._advance(0.8, hover)
            return "grasp_fail"
        pos = round(100 * (width - 1.5) / 41.5 + self.rng.uniform(-2, 2), 1)
        self.event("grasp", 2.0 + self.rng.uniform(-0.1, 0.2), to_tcp=hover[:2] + [grasp_z] + hover[3:],
                   gripper=(pos, 2), vel=20,
                   detail={"gripper_pos": pos, "gripper_state": 2, "grip_depth_mm": depth,
                           "item_height_mm": h, "expected_width_mm": width},
                   **common)
        sx, sy = BOX_SLOT0[0] + SLOT_PITCH_MM * (slot - 1), BOX_SLOT0[1]
        above = [sx, sy, 60.0, -179.9, 0.0, 0.0]
        self.event("move", 0.6, to_tcp=hover[:2] + [120.0] + hover[3:], vel=carry_vel, **common)
        if drop:
            self.event("carry", 2.0, to_tcp=above, drop_at=0.45, result="fail", cause="DROP_IN_CARRY",
                       vel=carry_vel,
                       detail={"gripper_pos_start": pos, "gripper_pos_end": 0.0, "gripper_state_end": 3},
                       **common)
            return "drop"
        self.event("carry", 3.1 - carry_vel / 60 + self.rng.uniform(0, 0.3), to_tcp=above, vel=carry_vel,
                   detail={"gripper_pos_start": pos, "gripper_pos_end": pos, "gripper_state_end": 2},
                   **common)
        release_z = WALL_TOP_Z + 2 + depth  # 손가락 끝이 벽 위 2 mm
        err = round(abs(self.rng.gauss(0, 0.8)), 2)
        self.event("place", 1.6, to_tcp=[sx, sy, release_z, -179.9, 0.0, 0.0], vel=15,
                   detail={"place_err_mm": err, "release_z_mm": release_z, "fingertip_above_wall_mm": 2.0},
                   **common)
        self.event("release", 0.9, gripper=(100.0, 1), vel=10,
                   detail={"gripper_pos_after": 100.0, "in_slot": True}, **common)
        self._advance(0.5, above)
        return "ok"

    def write(self, out: Path, meta: dict):
        log = out / "fr5_log"
        log.mkdir(parents=True, exist_ok=True)
        (log / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for name, rows in (("events", self.events), ("samples", self.samples), ("vision", self.vision)):
            with open(log / f"{name}.jsonl", "w", encoding="utf-8") as fh:
                for r in rows:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def _meta(run_id: str, started: str) -> dict:
    return {"schema": "fr5_log/1", "run_id": run_id, "task": "kitting", "scenario": "S2",
            "host": "fake", "git_commit": "fake", "started_at": started, "box": "box1",
            "tool": "kitting (fake)", "planned_items": 10}


def _cycle(r: FakeRun, cycle: int, order: list[str], dets: dict, special: dict | None = None) -> int:
    """한 사이클. special = {과일: dict(pick_place 옵션)}. 반환: 넣은 개수 (놓치면 거기서 멈춘다)."""
    r.scan_box(cycle)
    placed = 0
    for slot, fruit in enumerate(order, start=1):
        opts = (special or {}).get(fruit, {})
        outcome = r.pick_place(cycle, slot, fruit, dets[fruit], **opts.get("first", {}))
        if outcome == "grasp_fail":
            # 다시 인식해서 한 번 더
            new = r.scan_tray([fruit])[fruit]
            # 다시 본 위치 = 실제 위치 (첫 인식에서 true_offset_mm 만큼 어긋나 있었다)
            off = opts.get("first", {}).get("true_offset_mm", 0.0)
            new["x"], new["y"] = round(dets[fruit]["x"] + off * 0.6, 1), round(dets[fruit]["y"] - off * 0.8, 1)
            new["conf"] = round(r.rng.uniform(0.86, 0.94), 2)
            r.vision[-1]["score"] = new["conf"]
            moved = round(((new["x"] - dets[fruit]["x"]) ** 2 + (new["y"] - dets[fruit]["y"]) ** 2) ** 0.5, 1)
            r.vision[-1]["detail"]["rescan_for"] = fruit
            r.vision[-1]["detail"]["moved_from_previous_mm"] = moved
            dets[fruit] = new
            outcome = r.pick_place(cycle, slot, fruit, new, attempt=2)
        if outcome != "ok":
            return placed
        placed += 1
    return placed


def make_samples(out_root: Path) -> dict:
    expected = {}

    # 01 정상
    r = FakeRun(1)
    r.event("task_start", 0.1, task="kitting")
    r.read_card()
    dets = r.scan_tray(FIRST + SECOND)
    n = _cycle(r, 1, FIRST, dets)
    r.event("limo_wait", 24.0, detail={"reason": "LIMO 가 박스를 싣고 나갔다가 빈 박스로 돌아옴"})
    n += _cycle(r, 2, SECOND, dets)
    r.event("task_end", 0.1, detail={"items_placed": n, "status": "done"})
    r.write(out_root / "fr5_sample_01", _meta("fr5_sample_01", "2026-11-24T15:00:00+09:00"))
    expected["fr5_sample_01"] = {"status": "정상", "cause_codes": [], "note": "이상 없음. 10칸 모두 성공."}

    # 02 트레이 인식 위치 오차 → 빈손 → 다시 인식 후 성공
    r = FakeRun(2)
    r.event("task_start", 0.1, task="kitting")
    r.read_card()
    dets = r.scan_tray(FIRST + SECOND, low_conf={"orange": (0.41, 7.0)})
    n = _cycle(r, 1, FIRST, dets)
    r.event("limo_wait", 23.0, detail={"reason": "LIMO 가 박스를 싣고 나갔다가 빈 박스로 돌아옴"})
    n += _cycle(r, 2, SECOND, dets, {"orange": {"first": {"true_offset_mm": 7.0}}})
    r.event("task_end", 0.1, detail={"items_placed": n, "status": "done"})
    r.write(out_root / "fr5_sample_02", _meta("fr5_sample_02", "2026-11-24T15:10:00+09:00"))
    expected["fr5_sample_02"] = {
        "status": "재시도 후 완료", "cause_codes": ["VISION_POSE_ERROR", "VISION_LOW_CONFIDENCE"],
        "note": "오렌지 트레이 인식 신뢰도 0.41, 다시 인식했더니 위치가 약 7 mm 달라짐 → 첫 인식 위치 오차로 빈손 잡기."}

    # 03 카드 인식 실패 (멀고 작게 보임)
    r = FakeRun(3)
    r.event("task_start", 0.1, task="kitting")
    r.read_card(ok=False, height_mm=600, card_px=180)
    r.event("task_end", 0.1, result="fail", cause="CARD_UNKNOWN",
            detail={"items_placed": 0, "status": "aborted"})
    r.write(out_root / "fr5_sample_03", _meta("fr5_sample_03", "2026-11-24T15:20:00+09:00"))
    expected["fr5_sample_03"] = {
        "status": "중단", "cause_codes": ["CAMERA_TOO_FAR", "CARD_TOO_SMALL"],
        "note": "카메라 높이 600 mm, 카드 180 px (최소 약 300 px 필요) → 특징점 부족으로 카드 모름."}

    # 04 운반 중 놓침 (얕게 잡고 빠르게)
    r = FakeRun(4)
    r.event("task_start", 0.1, task="kitting")
    r.read_card()
    dets = r.scan_tray(FIRST + SECOND)
    n = _cycle(r, 1, FIRST, dets, {"pineapple": {"first": {"grip_depth": 5, "carry_vel": 60, "drop": True}}})
    r.event("task_end", 0.1, result="fail", cause="DROP_IN_CARRY",
            detail={"items_placed": n, "status": "aborted"})
    r.write(out_root / "fr5_sample_04", _meta("fr5_sample_04", "2026-11-24T15:30:00+09:00"))
    expected["fr5_sample_04"] = {
        "status": "중단", "cause_codes": ["GRIP_TOO_SHALLOW", "CARRY_SPEED_HIGH"],
        "note": "파인애플(높이 25 mm)을 5 mm 깊이로 얕게 잡고 운반 속도 60 % 로 옮기다 떨어뜨림 (다른 과일은 깊이 12 mm, 속도 30 %)."}

    (out_root / "fr5_expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
    return expected


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "samples"
    exp = make_samples(root)
    print(f"가짜 실행 {len(exp)}개 → {root}")
