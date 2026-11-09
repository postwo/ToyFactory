"""rosbag2(.db3)를 토픽별 메시지 리스트로 읽어온다. ROS 2 rosbag2_py 필요."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import rosbag2_py
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message
from rosidl_runtime_py import message_to_ordereddict


@dataclass
class BagMessage:
    t_sec: float  # 녹화 시작(0초) 기준 경과 시간
    data: dict


def read_bag(bag_path: str | Path) -> dict[str, list[BagMessage]]:
    """bag 디렉터리를 읽어 {topic_name: [BagMessage, ...]} 로 반환한다."""
    bag_path = str(bag_path)
    storage_options = rosbag2_py.StorageOptions(uri=bag_path, storage_id="sqlite3")
    converter_options = rosbag2_py.ConverterOptions(
        input_serialization_format="cdr", output_serialization_format="cdr"
    )

    reader = rosbag2_py.SequentialReader()
    reader.open(storage_options, converter_options)

    topic_types = {t.name: t.type for t in reader.get_all_topics_and_types()}
    msg_classes = {name: get_message(type_) for name, type_ in topic_types.items()}

    result: dict[str, list[BagMessage]] = {name: [] for name in topic_types}
    t_start_ns: int | None = None

    while reader.has_next():
        topic_name, raw_data, t_ns = reader.read_next()
        if t_start_ns is None:
            t_start_ns = t_ns
        msg = deserialize_message(raw_data, msg_classes[topic_name])
        data = message_to_ordereddict(msg)
        t_sec = (t_ns - t_start_ns) / 1e9
        result[topic_name].append(BagMessage(t_sec=t_sec, data=data))

    return result


if __name__ == "__main__":
    import sys
    import json

    bag = read_bag(sys.argv[1])
    for topic, msgs in bag.items():
        print(f"{topic}: {len(msgs)} msgs")
    if len(sys.argv) > 2 and sys.argv[2] == "--dump":
        topic = sys.argv[3]
        print(json.dumps([m.data for m in bag[topic][:5]], indent=2, default=str))
