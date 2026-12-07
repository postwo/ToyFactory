#!/usr/bin/env python3
"""키팅 -> AGV(LIMO) 자동주행 -> 과일 인식·꼬치 꽂기 -> AGV 복귀 를 이어서 한다 (로봇이 움직인다!). LIMO 는 중앙서버가 토픽으로 움직인다.

2026-12-02 사용자 결정: 패킹과 뚜껑 열기는 일단 뺀다. 중앙서버(skewer_relay.py)와는 토픽으로만 이야기한다 (skewer_link.py):
  1. run_kitting.py --card --no-wait --confirm-motion   카드를 읽고 이번 꼬치 5개를 키트박스에 넣는다
                                                        (5번 칸을 채우면 /kitting/kitbox_complete 가 나가 서버가 '키팅 끝' 을 안다)
  2. 팔이 벽 돌아가는 길(scan_kitbox_r -> via_wall_kitbox -> via_wall_assemble)로 LIMO 길에서 비킨다
     -> /skewer/arm_clear {kitting}  => 서버가 LIMO 를 출발시킨다 (대시보드 DRIVING)
  3. LIMO 가 ArUco 마커 앞에 서면(DOCKED) 서버가 /skewer/start 를 보낸다 (대시보드 ARRIVED). 여기서 기다린다
  4. skewer_run.py <카드 과일 5개> --auto   D435 막대 측정 후, 과일마다 scan_limo 에서 인식 -> 집기 -> 1번 꼬챙이에 꽂기 (카드 순서)
  5. 팔이 via_wall_assemble 로 비킨다 -> /skewer/arm_clear {skewer}  => 서버가 LIMO 를 복귀시킨다
  6. /skewer/limo_home 을 받으면 팔이 via_wall_kitbox -> scan_kitbox_r (다음 키팅 시작 자세) -> 대시보드 DONE
도중에 멈추면 /skewer/arm_clear {abort} 로 서버 상태를 처음으로 돌린다.

라운드 1 은 카드의 이번 꼬치(card_state.json 의 fruits)를 1번 꼬챙이에, 라운드 2 는 나중 꼬치(other_fruits)를 2번 꼬챙이에 꽂는다.
skewer.yaml 의 rounds 가 2 면 1~6 을 두 번 한다 (두 번째 키팅은 run_kitting.py --cycle2). 라운드 2 는 실물 확인 전이다.
어느 단계든 실패하면 그 자리에서 멈추고 '[멈춤] 이유  (원인 코드 X). 팔은 …' 한 줄을 남긴다 (process_launcher 가 읽어 대시보드로 알린다).
메인 서버가 mock 이 아니고 LIMO 가 연결돼 있어야 한다. 사람은 비상정지 버튼을 들고 지켜본다.
팔이 LIMO 길 밖에 있다고 믿는 자세(via_wall_assemble)는 사람이 확인해야 한다 (실물로 확인한 적 없음).

  PYTHONNOUSERSITE=1 python3 kitting/kitting_skewer.py [--skip-kitting] [--fruit blueberry,lemon,...] [--plan-only]
  --skip-kitting  키트박스가 이미 차 있을 때 2번부터 (서버는 kitbox_complete 를 못 받으므로 서버 쪽 시험이 따로 필요하다)
설정(자세 경로·속도·제한 시간·토픽): kitting/skewer.yaml
  --plan-only     하는 일만 출력한다
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Optional, Protocol

HERE = Path(__file__).resolve().parent
VISION = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(VISION))

import fr5_client  # noqa: E402
import motion_guard as MG  # noqa: E402
import progress as PG  # noqa: E402
import run_result as RR  # noqa: E402
import state_event as SE  # noqa: E402
from skewer_config import SkewerConfig  # noqa: E402
from skewer_link import ServerLink  # noqa: E402


class Stop(Exception):
    """어느 단계에서든 실패하면 그 자리에서 멈춘다. code 는 대시보드에 보이는 원인 코드."""

    def __init__(self, message: str, code: str) -> None:
        super().__init__(message)
        self.code = code


class Arm(Protocol):
    def goto(self, pose: str) -> None: ...


class RobotArm:
    """가르친 자세로 이동한다 (자동 모드·고장 확인 후)."""

    def __init__(self, velocity: int) -> None:
        self._velocity = velocity

    def goto(self, pose: str) -> None:
        sys.path.insert(0, str(VISION / "side_view"))
        from robot import Robot, RobotStop  # noqa: E402
        print(f"\n[이동] {pose} ({self._velocity}%)", flush=True)
        try:
            Robot().goto(pose, self._velocity)
        except RobotStop as e:
            raise Stop(f"{pose} 로 이동하지 못했습니다: {e}", "ARM_ROUTE_FAIL")


class Tools(Protocol):
    def run(self, args: list, what: str, code: str) -> None: ...


class SubprocessTools:
    """키팅·꼬치 프로그램을 별도 프로세스로 돌린다 (출력은 그대로 화면에)."""

    def run(self, args: list, what: str, code: str) -> None:
        print(f"\n[실행] {what}: {' '.join(args[1:])}", flush=True)
        # 꼬치 동안에도 키팅처럼 FR5 접속을 하나로 유지한다 (도구마다 접속하면 한 번에 약 4 초).
        # 2026-12-03: 서버는 끝나도 끄지 않는다 (접속 유지). 켜지 못하면 도구마다 따로 접속하지 않고 움직이기 전에 멈춘다.
        if Path(args[0]).name == "skewer_run.py" and not fr5_client.Server().start():
            raise Stop(f"FR5 서버를 켜지 못해 {what} 을(를) 시작하지 않습니다 (기록 {fr5_client.log_path()}).", "CONNECT_FAIL")
        with MG.child_running():
            code_ = subprocess.run([sys.executable, *args], cwd=VISION).returncode
        if code_ != 0:
            raise Stop(f"{what} 이(가) 멈췄습니다. 위 출력을 보세요.", code)
        MG.gate()                     # 자식이 도는 동안 걸린 정지를 놓치지 않는다


class CardFruits:
    """키팅이 읽은 카드의 이번 꼬치 과일 (카드 순서)."""

    def __init__(self, card_state: Path) -> None:
        self._file = card_state

    def read(self, not_before: float, override: Optional[str] = None, key: str = "fruits") -> list:
        if override:
            return [f.strip() for f in override.split(",") if f.strip()]
        state = json.loads(self._file.read_text())
        read_at = time.mktime(time.strptime(state["read_at"], "%Y-%m-%d %H:%M:%S"))
        if read_at < not_before - 1:      # 옛 카드 결과는 쓰지 않는다
            raise Stop(f"카드 결과가 이번 실행 것이 아닙니다 ({state['read_at']}). --fruit 로 과일을 직접 주세요.", "CARD_STALE")
        return list(state[key])


class NoStops:
    """시험·계획용: 정지 연결 없음."""

    def start(self) -> None: ...

    def gate(self) -> None: ...

    def close(self) -> None: ...


class DashboardStops:
    """키팅이 끝난 뒤부터 대시보드 정지를 이 프로세스가 받는다 (키팅 동안은 run_kitting 이 직접 받는다)."""

    def __init__(self) -> None:
        self._guard = None

    def start(self) -> None:
        from settings import VisionSettings
        if self._guard is None:
            path = VisionSettings.from_env().results_dir / "kitting" / "pause_pipeline"
            self._guard = MG.attach(path, SE.receiver(), SE.emit)

    def gate(self) -> None:
        MG.gate()

    def close(self) -> None:
        if self._guard is not None:
            self._guard.close()
            self._guard = None


class KittingSkewerPipeline:
    """키팅 -> (팔 비킴 -> 서버가 LIMO 출발 -> 정차 대기) -> 꼬치 -> (팔 비킴 -> 서버가 LIMO 복귀 -> 대기) -> 시작 자세.
    팔·실행 도구·서버 연결·알림을 밖에서 넣어 주므로 실물 없이 순서를 시험할 수 있다."""

    def __init__(self, config: SkewerConfig, arm: Arm, tools: Tools, link: ServerLink, cards: CardFruits,
                 notify=SE, say: Callable[[str], None] = print, stops=None) -> None:
        self.stops = stops or NoStops()
        self.c, self.arm, self.tools, self.link, self.cards, self.notify, self.say = config, arm, tools, link, cards, notify, say

    # ---- 단계 ----
    def _kitting(self, extra: list) -> None:
        self.tools.run([str(HERE / "run_kitting.py"), "--card", "--no-wait", "--confirm-motion", *extra], "키팅", "KITTING_FAIL")

    def _move(self, poses) -> None:
        for pose in poses:
            self.arm.goto(pose)

    def _tell_server(self, phase: str, number: int = 1) -> None:
        if phase != "abort":
            self.stops.gate()         # 일시정지 중에는 LIMO 를 출발시키지 않는다
        try:
            self.link.send_arm_clear(phase) if number == 1 else self.link.send_arm_clear(phase, number)
        except Exception as e:                     # noqa: BLE001
            raise Stop(f"서버에 팔이 비켰다고 알리지 못했습니다 ({phase}): {e}", "SERVER_LINK_FAIL")

    def _wait_for(self, topic: str, timeout_s: float, what: str, code: str) -> None:
        if self.link.wait(topic, timeout_s) is None:
            raise Stop(f"{timeout_s:.0f} 초 안에 {what}({topic}) 이 오지 않았습니다. 서버 로그를 보세요.", code)

    def _skewer(self, fruits: list, number: int = 1) -> None:
        rod = [] if number == 1 else ["--skewer", str(number)]
        self.tools.run([str(VISION / "side_view" / "skewer_run.py"), ",".join(fruits), "--auto", "--server-order", *rod],
                       f"꼬치 꽂기 ({len(fruits)}개)", "SKEWER_FAIL")

    # ---- 전체 ----
    def _round(self, number: int, started: float, fruit_override: Optional[str], skip_kitting: bool, kitting_args: tuple,
               resume: bool = False) -> list:
        """꼬치 하나: 키팅 -> LIMO 왕복과 꽂기 -> 시작 자세. 라운드 2 는 카드의 나중 과일을 2번 꼬챙이에 꽂는다."""
        if number == 2:
            self.notify.set_round(2)
        if not skip_kitting:
            self.stops.gate()
            self.stops.close()        # 키팅 동안의 대시보드 정지는 run_kitting 이 직접 받는다
            if resume:
                self.tools.run([str(HERE / "run_kitting.py"), "--continue", "--confirm-motion", *kitting_args], "키팅 이어 하기", "KITTING_FAIL")
            elif number == 1:
                self._kitting(list(kitting_args))
            else:
                self.tools.run([str(HERE / "run_kitting.py"), "--cycle2", "--confirm-motion", *kitting_args], "키팅 (라운드 2)", "KITTING_FAIL")
        self.stops.start()
        not_before = 0.0 if skip_kitting else started
        fruits = (self.cards.read(not_before, fruit_override) if number == 1
                  else self.cards.read(not_before, fruit_override, "other_fruits"))
        self.say(f"\n{number}번 꼬챙이에 꽂을 순서(카드): {', '.join(fruits)}")
        self._move(self.c.leave_kitbox)
        self._tell_server("kitting", number)                           # 서버가 LIMO 를 출발시킨다
        self.say(f"LIMO 정차를 기다립니다 ({self.c.topic_start})")
        self._wait_for(self.c.topic_start, self.c.station_arrive_s, "LIMO 정차 알림", "LIMO_NOT_ARRIVED")
        self._skewer(fruits, number)
        self._move(self.c.retreat)
        self._tell_server("skewer", number)                            # 서버가 LIMO 를 복귀시킨다
        self._wait_for(self.c.topic_limo_home, self.c.limo_home_s, "LIMO 복귀 알림", "LIMO_NOT_RETURNED")
        self._move(self.c.back_to_kitbox)
        return fruits

    def run(self, fruit_override: Optional[str] = None, skip_kitting: bool = False, kitting_args: tuple = (),
            only_round: int = 0, resume_round: int = 0) -> None:
        """resume_round: 멈춘 라운드의 남은 키팅부터 하고 그 뒤 단계를 이어 한다 (카드는 다시 읽지 않는다).
        only_round 가 0 이면 설정의 rounds 만큼. --fruit 로 과일을 직접 주면 한 라운드만 한다. skip_kitting 은 첫 라운드에만."""
        started = time.time()
        numbers = [only_round] if only_round else list(range(resume_round or 1, max(self.c.rounds, resume_round or 1) + 1))
        if fruit_override:
            numbers = numbers[:1]
        try:
            count = 0
            for index, number in enumerate(numbers):
                resume = bool(resume_round) and index == 0
                count += len(self._round(number, 0.0 if resume_round else started, fruit_override, skip_kitting and index == 0,
                                         kitting_args, resume))
            self.notify.emit("DONE")
            self.say(f"\n완료: 꼬치 {len(numbers)}개 (과일 {count}개) -> LIMO 복귀 -> 시작 자세")
        except (Stop, MG.Stopped, KeyboardInterrupt):
            self._abort()
            raise

    def run_from_recognition(self, fruit_override: Optional[str] = None, start_pose: str = "") -> None:
        """임시 시험 (2026-12-03): 키팅과 LIMO 이동을 건너뛰고 대시보드 9단계(물품 인식)부터. LIMO 는 사람이 정차 자리에 미리 둔다.
        서버에는 알리지 않으므로 LIMO 는 움직이지 않는다. 끝나면 팔은 retreat 자세에 남는다."""
        self.stops.start()
        fruits = self.cards.read(0.0, fruit_override)
        self.say(f"\n[9단계부터] 키팅·LIMO 이동을 건너뜁니다. 1번 꼬챙이 순서: {', '.join(fruits)}")
        self.notify.emit("OPERATOR_START")
        self.notify.emit("SKEWERING")                                      # 대시보드를 바로 10단계(꼬챙이 꽂기)로
        if start_pose == "scan_kitbox_r":    # 벽 돌아가는 길은 키팅 쪽에서 출발할 때만. 조립 쪽(via_wall_assemble, scan_limo)에서는 바로 인식하러 간다
            self._move(self.c.leave_kitbox)
        self._skewer(fruits)
        self._move(self.c.retreat)
        self.say("\n꼬치 끝. LIMO 는 움직이지 않았고 팔은 비켜선 자세에 있습니다.")

    def _abort(self) -> None:
        try:
            self.link.send_arm_clear("abort")                              # 서버 상태를 처음으로
        except Exception:                                                  # noqa: BLE001
            pass


def assembly_side_gap(joints: list, near: list, scan: list) -> float:
    """관절 각도가 조립 쪽 구간(via_wall_assemble ~ scan_limo)에서 가장 가까운 점과 얼마나 다른지 [도, 관절 중 최대]."""
    return min(max(abs(j - (a + (b - a) * k / 200)) for j, a, b in zip(joints, near, scan)) for k in range(201))


def check_start_pose(tol_deg: float = 3.0, side_tol_deg: float = 20.0) -> str:
    """--from-recognition 의 출발 자리. 키팅 쪽은 scan_kitbox_r 에서만 (벽 돌아가는 길을 탄다).
    조립 쪽은 via_wall_assemble ~ scan_limo 구간에서 side_tol_deg 안이면 바로 scan_limo 로 간다 (2026-12-03 사용자 지시).
    키팅 쪽 자세는 이 구간과 76 도 넘게 떨어져 있어 섞이지 않는다."""
    import csv
    import arm
    with open(VISION.parent / "manipulator" / "taught_poses.csv", encoding="utf-8") as f:
        poses = {r["name"]: [float(r[f"j{i}"]) for i in range(1, 7)] for r in csv.DictReader(f)}
    joints = arm.read_joints()
    if max(abs(a - b) for a, b in zip(joints, poses["scan_kitbox_r"])) <= tol_deg:
        return "scan_kitbox_r"
    if assembly_side_gap(joints, poses["via_wall_assemble"], poses["scan_limo"]) <= side_tol_deg:
        return "assembly_side"
    raise Stop("팔이 조립 쪽(via_wall_assemble ~ scan_limo 근처)이나 scan_kitbox_r 에 있어야 시작합니다. 움직이지 않았습니다.", "ARM_NOT_AT_START")


def build(config: SkewerConfig) -> tuple:
    """실물 연결을 만든다. 서버의 start 를 놓치지 않게 키팅 전에 미리 연다."""
    from skewer_link import SkewerLink
    return RobotArm(config.travel_vel), SubprocessTools(), SkewerLink(config), CardFruits(config.card_state)


def estop_result() -> int:
    reason = "대시보드 비상정지로 멈췄습니다"
    print(f"\n[멈춤] {reason}  (원인 코드 {MG.ESTOP_CODE}). 팔은 지금 자리에 있습니다.")
    RR.emit({"ok": False, "code": MG.ESTOP_CODE, "reason": reason})
    return 1


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-kitting", action="store_true")
    ap.add_argument("--round", type=int, choices=(1, 2), default=0, help="이 라운드만 한다 (기본: skewer.yaml 의 rounds)")
    ap.add_argument("--fruit", help="카드 대신 쓸 과일 (쉼표로 여러 개)")
    ap.add_argument("--resume", action="store_true", help="멈춘 키팅의 남은 재료부터 이어 하고 뒤 단계를 계속한다")
    ap.add_argument("--from-recognition", action="store_true", help="임시: 키팅·LIMO 이동 없이 물품 인식(꼬치)부터")
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("kitting_args", nargs="*", help="run_kitting.py 에 더 넘길 옵션")
    a = ap.parse_args(argv)
    config = SkewerConfig.load()
    if a.plan_only:
        print("계획만: 키팅 -> " + " -> ".join(config.leave_kitbox) + f" -> arm_clear(kitting) -> 서버가 LIMO 출발 -> {config.topic_start} 대기 "
              f"-> skewer_run --auto -> {' -> '.join(config.retreat)} -> arm_clear(skewer) -> 서버가 LIMO 복귀 -> {config.topic_limo_home} 대기 "
              f"-> {' -> '.join(config.back_to_kitbox)}")
        return 0
    resume_round = 0
    if a.resume:
        record = PG.load(PG.path_in(config.card_state.parent))
        try:
            read_at = json.loads(config.card_state.read_text()).get("read_at")
        except (OSError, ValueError):
            read_at = None
        why = PG.refusal(record, read_at, time.time())
        if why:
            print(f"[멈춤] {why}  (원인 코드 RESUME_UNAVAILABLE). 팔은 움직이지 않았습니다.")
            RR.emit({"ok": False, "code": "RESUME_UNAVAILABLE", "reason": why})
            return 1
        resume_round = int(record["round"])
    SE.start()
    link = None
    stops = DashboardStops()
    try:
        arm, tools, link, cards = build(config)
        pipeline = KittingSkewerPipeline(config, arm, tools, link, cards, stops=stops)
        if a.from_recognition:
            pose = check_start_pose()
            pipeline.run_from_recognition(a.fruit, pose)
        else:
            pipeline.run(a.fruit, a.skip_kitting, tuple(a.kitting_args), a.round, resume_round)
    except (Stop, MG.Stopped) as e:
        if MG.stopped():
            return estop_result()
        code = getattr(e, "code", "SKEWER_FAIL")
        print(f"\n[멈춤] {e}  (원인 코드 {code}). 팔은 지금 자리에 있습니다.")
        if isinstance(e, MG.Stopped):
            RR.emit({"ok": False, "code": code, "reason": str(e)})
        return 1
    except KeyboardInterrupt:
        if MG.stopped():
            return estop_result()
        print("\n[중단] Ctrl+C. 움직이는 중이면 비상정지를 쓰세요.")
        return 130
    finally:
        stops.close()
        if link is not None:
            link.close()
        SE.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
