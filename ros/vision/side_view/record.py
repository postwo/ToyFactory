#!/usr/bin/env python3
"""꼬챙이 삽입 한 번마다의 자동 기록. 인식한 위치와 실제로 맞춘 위치의 차이를 모아 오차 분석과 MuJoCo 보정에 쓴다.

팔에 새 명령을 보내지 않는다: skewer_run 이 이미 읽고 보내는 값을 옆에서 받아 적기만 한다.
기록에 실패해도 꼬챙이 작업은 계속한다.

  results/skewer_data/<날짜>/<시각>_<과일>_rod<막대>/
      events.jsonl   순서대로의 사건 (검출, 이동 목표, 실제 자세·관절, 그리퍼, 웹캠 측정, 사진 맞춤)
      record.json    요약 (결과, 기준 위치, 맞춘 뒤 위치, 보정량, 걸린 시간)
      *.jpg          그 순간의 웹캠 화면
      label.json     사람이 확인한 결과 (아래 label 명령)

  python3 side_view/record.py list                       # 기록 목록
  python3 side_view/record.py label last ok              # 마지막 것이 실제로 잘 꽂혔다
  python3 side_view/record.py label <폴더이름> fail "구멍 옆을 눌렀음"
  python3 side_view/record.py csv                        # results/skewer_data/insertions.csv
"""
from __future__ import annotations

import csv
import json
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, Optional

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parent / "results" / "skewer_data"
JOINTS = re.compile(r"관절 \[deg\]\s*:\s*((?:-?[\d.]+,?\s*){6})")
TCP = re.compile(r"TCP 위치 \[mm\]: x (-?[\d.]+), y (-?[\d.]+), z (-?[\d.]+)")
RPY = re.compile(r"TCP 자세 \[deg\]: rx (-?[\d.]+), ry (-?[\d.]+), rz (-?[\d.]+)")


def plain(value):
    """json 에 쓸 수 있는 값으로 (numpy 숫자·배열 포함)."""
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if hasattr(value, "tolist"):
        return plain(value.tolist())
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def parse_pose(text: str) -> Optional[dict]:
    tcp = TCP.search(text)
    if not tcp:
        return None
    out = {"tcp": [float(v) for v in tcp.groups()]}
    rpy, joints = RPY.search(text), JOINTS.search(text)
    if rpy:
        out["rpy"] = [float(v) for v in rpy.groups()]
    if joints:
        out["joints"] = [float(v) for v in re.findall(r"-?[\d.]+", joints.group(1))]
    return out


class Attempt:
    def __init__(self, folder: Path, head: dict, clock: Callable[[], float]) -> None:
        self.folder, self.clock, self.start = folder, clock, clock()
        folder.mkdir(parents=True, exist_ok=True)
        self.summary = {**head, "result": "running", "released": False, "moves": 0, "final_xy": None, "grip_percent": None}
        self.event("start", **head)

    def event(self, kind: str, **data) -> None:
        line = {"t": round(self.clock() - self.start, 2), "kind": kind, **plain(data)}
        with open(self.folder / "events.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")

    def finish(self, result: str, reason: str = "") -> None:
        s = self.summary
        s.update(result=result, reason=reason, seconds=round(self.clock() - self.start, 1))
        if s["final_xy"] and s.get("ref_xy"):
            s["shift_from_ref_mm"] = [round(a - b, 2) for a, b in zip(s["final_xy"], s["ref_xy"])]
        self.event("end", result=result, reason=reason)
        (self.folder / "record.json").write_text(json.dumps(plain(s), ensure_ascii=False, indent=1), encoding="utf-8")


class Recorder:
    def __init__(self, root: Path = DEFAULT_ROOT, clock: Callable[[], float] = time.time) -> None:
        self.root, self.clock = Path(root), clock
        self.current: Optional[Attempt] = None
        self._frame = None
        self._shots = 0
        self._warned = False

    def _safe(self, work: Callable[[], None]) -> None:
        """기록 때문에 팔 작업이 멈추거나 달라지면 안 된다."""
        if self.current is None:
            return
        try:
            work()
        except Exception as e:  # noqa: BLE001
            if not self._warned:
                self._warned = True
                print(f"  [기록 실패] {e} (작업은 계속합니다)")

    def note(self, kind: str, **data) -> None:
        self._safe(lambda: self.current.event(kind, **data))

    def snapshot(self, label: str) -> None:
        def work() -> None:
            if self._frame is None:
                return
            import cv2
            self._shots += 1
            name = f"{self._shots:02d}_{label}.jpg"
            cv2.imwrite(str(self.current.folder / name), self._frame)
            self.current.event("photo", file=name)
        self._safe(work)

    @contextmanager
    def fruit(self, name: str, rod: int, ref: Optional[dict]) -> Iterator[None]:
        try:
            stamp = time.localtime(self.clock())
            base = self.root / time.strftime("%Y%m%d", stamp) / f"{time.strftime('%H%M%S', stamp)}_{name}_rod{rod}"
            folder, n = base, 1
            while folder.exists():
                n += 1
                folder = base.with_name(f"{base.name}_{n}")
            head = {"fruit": name, "rod": rod, "at": time.strftime("%Y-%m-%d %H:%M:%S", stamp),
                    "ref_xy": plain((ref or {}).get("xy")), "ref_grip_percent": (ref or {}).get("grip_percent")}
            self.current, self._frame, self._shots = Attempt(folder, head, self.clock), None, 0
        except Exception as e:  # noqa: BLE001
            print(f"  [기록 실패] {e} (작업은 계속합니다)")
            self.current = None
        result, reason = "released", ""
        try:
            yield
        except BaseException as e:
            result, reason = "stopped", str(e) or type(e).__name__
            raise
        finally:
            self.snapshot("end")
            self._safe(lambda: self.current.finish(result, reason))
            self.current = None

    def attach(self, run) -> None:
        """SkewerRun 하나의 로봇·웹캠·사진 맞춤을 감싼다. 돌려주는 값과 예외는 그대로다."""
        robot, webcam = run.robot, run.webcam
        tool, move, gripper, grip = robot._tool, robot.move, robot.gripper, robot.grip
        frame, hole, push, match = webcam.frame, webcam.hole_offset, webcam.rod_push, run._match_photo

        def tool_(*args, **kw):
            out = tool(*args, **kw)
            if tuple(args[:2]) == ("pose_tool", "show"):
                self._safe(lambda: self.current.event("pose", **(parse_pose(out) or {})))
            return out

        def move_(x, y, z, rpy, vel):
            self.note("move", target=[x, y, z], rpy=rpy, vel=vel)
            try:
                move(x, y, z, rpy, vel)
            except BaseException as e:
                self.note("move_failed", error=str(e)[:300])
                raise
            self._safe(lambda: self.current.summary.update(moves=self.current.summary["moves"] + 1))

        def gripper_():
            state, percent = gripper()
            self.note("gripper", state=state, percent=percent)
            self._safe(lambda: state == 2 and self.current.summary.update(grip_percent=percent))
            return state, percent

        def grip_(percent, force=30):
            self.note("grip_command", percent=percent, force=force)
            if percent == 100 and self.current is not None and self.current.summary["grip_percent"] is not None:
                self.snapshot("before_release")
            grip(percent, force)
            self._safe(lambda: percent == 100 and self.current.summary["grip_percent"] is not None
                       and self.current.summary.update(released=True))

        def frame_(*args, **kw):
            self._frame = frame(*args, **kw)
            return self._frame

        def hole_(*args, **kw):
            result = hole(*args, **kw)
            self.note("hole", near=kw.get("near"), white=kw.get("white", False), offset=result)
            return result

        def push_(*args, **kw):
            result = push(*args, **kw)
            self.note("rod_push", du=result[0], dv=result[1], score=result[2])
            return result

        def match_(z, x, y, ref, start, reference):
            if z >= run.insert["measure_z"] - 0.5:
                self.snapshot("before_match")
            try:
                new_x, new_y, ok = match(z, x, y, ref, start, reference)
            except BaseException as e:
                self.note("match_failed", z=z, xy=[x, y], error=str(e)[:300])
                self.snapshot(f"match_failed_{z:.0f}")
                raise
            self.note("match", z=z, xy_in=[x, y], xy_out=[new_x, new_y], ok=ok)
            self._safe(lambda: self.current.summary.update(final_xy=[round(float(new_x), 2), round(float(new_y), 2)]))
            self.snapshot(f"match_{z:.0f}")
            return new_x, new_y, ok

        robot._tool, robot.move, robot.gripper, robot.grip = tool_, move_, gripper_, grip_
        webcam.frame, webcam.hole_offset, webcam.rod_push = frame_, hole_, push_
        run._match_photo = match_


# ---------------------------------------------------------------- 보기와 정리
def attempts(root: Path = DEFAULT_ROOT) -> list:
    rows = []
    for file in sorted(Path(root).glob("*/*/record.json")):
        data = json.loads(file.read_text(encoding="utf-8"))
        label = file.parent / "label.json"
        data.update(json.loads(label.read_text(encoding="utf-8")) if label.exists() else {})
        rows.append({"id": file.parent.name, "folder": str(file.parent), **data})
    return sorted(rows, key=lambda r: r.get("at", ""))


def set_label(which: str, ok: bool, note: str = "", root: Path = DEFAULT_ROOT) -> str:
    rows = attempts(root)
    found = rows[-1:] if which == "last" else [r for r in rows if r["id"] == which]
    if len(found) != 1:
        raise SystemExit(f"기록을 하나로 정하지 못했습니다: {which}")
    (Path(found[0]["folder"]) / "label.json").write_text(json.dumps({"human_ok": ok, "human_note": note}, ensure_ascii=False), encoding="utf-8")
    return found[0]["id"]


FIELDS = ["at", "id", "fruit", "rod", "result", "released", "human_ok", "grip_percent", "ref_grip_percent", "ref_xy", "final_xy",
          "shift_from_ref_mm", "moves", "seconds", "reason", "human_note"]


def main(argv: list, root: Path = DEFAULT_ROOT) -> None:
    if argv[:1] == ["label"] and len(argv) >= 3 and argv[2] in ("ok", "fail"):
        print("표시했습니다:", set_label(argv[1], argv[2] == "ok", " ".join(argv[3:]), root))
    elif argv == ["list"]:
        for r in attempts(root):
            print(f"{r['id']:38s} {r['result']:8s} 확인 {r.get('human_ok', '-')!s:5s} 보정 {r.get('shift_from_ref_mm')} "
                  f"그리퍼 {r.get('grip_percent')}% {r.get('seconds')}초 {r.get('reason', '')[:50]}")
        print(f"모두 {len(attempts(root))}건")
    elif argv == ["csv"]:
        out = Path(root) / "insertions.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            w.writeheader()
            w.writerows(attempts(root))
        print("저장", out)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
