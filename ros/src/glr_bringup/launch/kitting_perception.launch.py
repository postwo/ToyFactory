"""키팅 인식 노드 실행: 카드 인식(card_reader) + 작업박스 재료 위치 발행(publish_workbox).

사용 (realsense2_camera 노드가 켜져 있는 ROS_DOMAIN_ID 의 셸에서):
  ros2 launch glr_bringup kitting_perception.launch.py                  # 메인 서버 없이 (create_order:=false 가 기본)
  ros2 launch glr_bringup kitting_perception.launch.py create_order:=true   # 카드를 읽으면 메인 서버에 주문도 만든다
그 다음 다른 셸에서 키팅 실행:
  PYTHONNOUSERSITE=1 python3 kitting/run_kitting.py --card --confirm-motion

두 노드는 요청이 올 때만 일한다 (팔을 움직이지 않는다).
  card_reader        /perception/read_card (서비스) → 카드를 읽어 /perception/card_page, /perception/card_order 발행
  publish_workbox    /perception/scan_workspace (서비스) → 작업박스를 찍어 /perception/workbox_items 발행
                     run_kitting.py 가 첫 재료를 집기 전에 이 서비스를 부른다 (팔이 scan_workbox_r 에 있을 때).
                     시작할 때는 찍지 않는다 (그때 팔이 어디 있는지 모른다). initial_scan:=true 로 켤 수 있다.

publish_workbox.py 는 ros/vision 의 스크립트다 (ROS 패키지가 아님). 위치는 환경 변수 GLR_VISION_DIR,
없으면 이 파일이 소스 트리에 있을 때의 ros/vision. 도메인은 지금 셸의 ROS_DOMAIN_ID 를 그대로 쓴다.
"""
import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

HERE = os.path.dirname(os.path.realpath(__file__))


def vision_dir():
    """ros/vision 폴더. GLR_VISION_DIR 이 먼저, 없으면 소스 트리 위치(…/ros/src/glr_bringup/launch → …/ros/vision)."""
    cand = [os.environ.get('GLR_VISION_DIR', ''), os.path.normpath(os.path.join(HERE, '..', '..', '..', 'vision'))]
    for path in cand:
        path = os.path.expanduser(path)
        if path and os.path.isfile(os.path.join(path, 'kitting', 'publish_workbox.py')):
            return path
    raise RuntimeError('ros/vision 폴더를 찾지 못했다 (kitting/publish_workbox.py 가 있는 곳). '
                       '환경 변수 GLR_VISION_DIR 에 ros/vision 경로를 export 하세요.')


def _workbox(context, *_):
    root = vision_dir()
    cmd = ['python3', os.path.join(root, 'kitting', 'publish_workbox.py')]
    if LaunchConfiguration('initial_scan').perform(context) != 'true':
        cmd.append('--no-initial')
    # PYTHONNOUSERSITE=1: ~/.local 의 pip cv2(Qt)가 아니라 시스템 cv2 를 쓴다 (다른 vision 스크립트와 같다).
    return [ExecuteProcess(cmd=cmd, cwd=root, additional_env={'PYTHONNOUSERSITE': '1'},
                           name='publish_workbox', output='screen', emulate_tty=True)]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('create_order', default_value='false',
                              description='true 면 카드 인식 결과로 메인 서버에 주문을 만든다 (서버가 꺼져 있으면 읽기가 실패한다)'),
        DeclareLaunchArgument('initial_scan', default_value='false',
                              description='true 면 시작할 때 한 번 찍어 발행한다 (팔이 scan_workbox_r 에 있을 때만)'),
        Node(package='glr_card_reader', executable='card_reader_node', name='card_reader', output='screen',
             parameters=[{'create_order': ParameterValue(LaunchConfiguration('create_order'), value_type=bool)}]),
        OpaqueFunction(function=_workbox),
    ])
