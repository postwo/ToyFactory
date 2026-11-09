"""bag_reader.read_bag() 결과를 몇 KB짜리 요약 dict로 압축한다."""
from __future__ import annotations

import math
import statistics
from collections import Counter

from analysis.bag_reader import BagMessage

DIAG_LEVEL_NAME = {0: "OK", 1: "WARN", 2: "ERROR", 3: "STALE"}
SCAN_CLOSE_THRESHOLD_M = 0.3  # 이 거리보다 가까우면 "근접 장애물"로 취급


def _diag_level(level_field) -> int:
    # diagnostic_msgs/DiagnosticStatus.level 은 byte라 1글자 문자열로 역직렬화됨
    if isinstance(level_field, str):
        return ord(level_field)
    return int(level_field)


def _quat_to_yaw(q: dict) -> float:
    x, y, z, w = q["x"], q["y"], q["z"], q["w"]
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def summarize_cmd_vel(msgs: list[BagMessage]) -> dict:
    if not msgs:
        return {"commands": 0}
    linear_x = [m.data["linear"]["x"] for m in msgs]
    angular_z = [m.data["angular"]["z"] for m in msgs]
    nonzero = sum(1 for v in linear_x if abs(v) > 1e-3) + sum(
        1 for v in angular_z if abs(v) > 1e-3 and abs(linear_x[angular_z.index(v)]) <= 1e-3
    )
    return {
        "commands": len(msgs),
        "max_linear_x_mps": round(max(linear_x, key=abs), 3),
        "max_angular_z_radps": round(max(angular_z, key=abs), 3),
        "zero_commands": sum(1 for v, w in zip(linear_x, angular_z) if abs(v) < 1e-3 and abs(w) < 1e-3),
    }


def summarize_odom(msgs: list[BagMessage]) -> dict:
    if len(msgs) < 2:
        return {"samples": len(msgs)}
    xs = [m.data["pose"]["pose"]["position"]["x"] for m in msgs]
    ys = [m.data["pose"]["pose"]["position"]["y"] for m in msgs]
    speeds = [
        math.hypot(m.data["twist"]["twist"]["linear"]["x"], m.data["twist"]["twist"]["linear"]["y"])
        for m in msgs
    ]
    path_length = sum(
        math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1]) for i in range(1, len(xs))
    )
    return {
        "samples": len(msgs),
        "path_length_m": round(path_length, 3),
        "final_position_m": {"x": round(xs[-1], 3), "y": round(ys[-1], 3)},
        "max_speed_mps": round(max(speeds), 3),
        "avg_speed_mps": round(statistics.mean(speeds), 3),
    }


def summarize_imu(msgs: list[BagMessage]) -> dict:
    if not msgs:
        return {"samples": 0}
    az = [m.data["angular_velocity"]["z"] for m in msgs]
    lin_z = [m.data["linear_acceleration"]["z"] for m in msgs]
    return {
        "samples": len(msgs),
        "angular_velocity_z_std_radps": round(statistics.pstdev(az), 4),
        "max_abs_angular_velocity_z_radps": round(max(abs(v) for v in az), 3),
        "linear_acceleration_z_mean_mps2": round(statistics.mean(lin_z), 3),
    }


def summarize_scan(msgs: list[BagMessage]) -> dict:
    if not msgs:
        return {"frames": 0}
    min_ranges = []
    no_valid_count = 0
    close_count = 0
    for m in msgs:
        rmin, rmax = m.data["range_min"], m.data["range_max"]
        valid = [r for r in m.data["ranges"] if rmin < r < rmax and not math.isinf(r)]
        if not valid:
            no_valid_count += 1
            continue
        mn = min(valid)
        min_ranges.append(mn)
        if mn < SCAN_CLOSE_THRESHOLD_M:
            close_count += 1
    return {
        "frames": len(msgs),
        "min_range_overall_m": round(min(min_ranges), 3) if min_ranges else None,
        "no_valid_range_ratio": round(no_valid_count / len(msgs), 3),
        "close_obstacle_ratio": round(close_count / len(msgs), 3),
        "close_obstacle_threshold_m": SCAN_CLOSE_THRESHOLD_M,
    }


def summarize_diagnostics(msgs: list[BagMessage]) -> dict:
    counts = Counter()
    non_ok_samples: list[dict] = []
    for m in msgs:
        for status in m.data["status"]:
            level = _diag_level(status["level"])
            counts[DIAG_LEVEL_NAME.get(level, str(level))] += 1
            if level != 0 and len(non_ok_samples) < 5:
                non_ok_samples.append(
                    {
                        "t_s": round(m.t_sec, 2),
                        "level": DIAG_LEVEL_NAME.get(level, str(level)),
                        "name": status["name"],
                        "message": status["message"],
                    }
                )
    return {"level_counts": dict(counts), "non_ok_samples": non_ok_samples}


def summarize_limo_status(msgs: list[BagMessage]) -> dict:
    if not msgs:
        return {"samples": 0}
    voltages = [m.data["battery_voltage"] for m in msgs]
    error_codes = Counter(m.data["error_code"] for m in msgs)
    control_modes = Counter(m.data["control_mode"] for m in msgs)
    return {
        "samples": len(msgs),
        "battery_voltage_min": round(min(voltages), 2),
        "battery_voltage_max": round(max(voltages), 2),
        "error_codes_seen": dict(error_codes),
        "control_modes_seen": dict(control_modes),
    }


def build_anomalies(summary: dict) -> list[dict]:
    """간단한 규칙 기반 예비 플래그. LLM이 참고용 근거로 쓴다 (판정 자체는 LLM이 함)."""
    anomalies = []
    diag = summary.get("diagnostics", {}).get("level_counts", {})
    if diag.get("ERROR", 0) > 0:
        anomalies.append({"metric": "diagnostics.ERROR", "count": diag["ERROR"]})
    if diag.get("WARN", 0) > 0:
        anomalies.append({"metric": "diagnostics.WARN", "count": diag["WARN"]})
    scan = summary.get("scan", {})
    if scan.get("close_obstacle_ratio", 0) > 0.05:
        anomalies.append({"metric": "scan.close_obstacle_ratio", "value": scan["close_obstacle_ratio"]})
    if scan.get("no_valid_range_ratio", 0) > 0.1:
        anomalies.append({"metric": "scan.no_valid_range_ratio", "value": scan["no_valid_range_ratio"]})
    limo = summary.get("limo_status", {})
    if limo.get("error_codes_seen") and any(k != 0 for k in limo["error_codes_seen"]):
        anomalies.append({"metric": "limo_status.error_code", "value": limo["error_codes_seen"]})
    return anomalies


def summarize_bag(bag: dict[str, list[BagMessage]], run_name: str) -> dict:
    duration_s = max((m.t_sec for msgs in bag.values() for m in msgs), default=0.0)
    summary = {
        "run": run_name,
        "duration_s": round(duration_s, 2),
        "topic_counts": {t: len(m) for t, m in bag.items()},
        "cmd_vel": summarize_cmd_vel(bag.get("/cmd_vel", [])),
        "odom": summarize_odom(bag.get("/odom", [])),
        "imu": summarize_imu(bag.get("/imu", [])),
        "scan": summarize_scan(bag.get("/scan", [])),
        "diagnostics": summarize_diagnostics(bag.get("/diagnostics", [])),
        "limo_status": summarize_limo_status(bag.get("/limo_status", [])),
    }
    summary["anomalies"] = build_anomalies(summary)
    return summary


if __name__ == "__main__":
    import sys
    import json

    from analysis.bag_reader import read_bag

    bag_path = sys.argv[1]
    run_name = sys.argv[2] if len(sys.argv) > 2 else bag_path.rstrip("/").split("/")[-1]
    bag = read_bag(bag_path)
    print(json.dumps(summarize_bag(bag, run_name), indent=2, ensure_ascii=False))
