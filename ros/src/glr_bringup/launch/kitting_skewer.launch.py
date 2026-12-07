"""키팅 -> LIMO -> 꼬치 -> 복귀 흐름에 필요한 것을 한 번에 켠다: 카드 인식·작업박스 노드, 꼬치용 웹캠, 시작 버튼 실행기 (+ 선택으로 fr5_server).

사용 (ROS 와 ~/toyfactory_run/glr_ws/install 을 source 하고 ROS_DOMAIN_ID=87, ROS_LOCALHOST_ONLY=0 인 셸에서):
  ros2 launch glr_bringup kitting_skewer.launch.py                         # 움직이지 않는 시험: 시작 버튼을 받아도 계획만 한다 (plan_only:=true 가 기본)
  ros2 launch glr_bringup kitting_skewer.launch.py plan_only:=false        # 실제로 움직인다 (비상정지를 들고 있을 것)
  ros2 launch glr_bringup kitting_skewer.launch.py fr5_server:=true        # fr5_server 도 함께 (이미 켜져 있으면 쓰지 않는다)
  ros2 launch glr_bringup kitting_skewer.launch.py webcam:=false           # 웹캠 없이 (꼬치 단계는 웹캠이 있어야 한다)

켜지 않는 것 (따로 켠다): 메인 서버(ros2 launch glr_bringup all.launch.py only:=main 또는 main_server_node), LIMO 의 real_launch.py (LIMO 에서),
rosbridge·domain_bridge(~/toyfactory_run), 대시보드. 메인 서버는 mock 이 아니어야 LIMO 중계가 이어진다.
기존 launch 파일을 그대로 쓴다: kitting_perception.launch.py (카드 인식·작업박스), manipulator.launch.py 의 fr5_server 켜기.
경로는 환경 변수 GLR_VISION_DIR(ros/vision), GLR_CARDS_DIR 로 바꿀 수 있고, 없으면 소스 트리 위치를 쓴다.
"""
import importlib.util
import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription, OpaqueFunction
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration

HERE = os.path.dirname(os.path.realpath(__file__))


def _load(name):
    """같은 폴더의 다른 launch 파일의 함수를 다시 쓴다."""
    spec = importlib.util.spec_from_file_location(name.replace('.', '_'), os.path.join(HERE, name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _launcher(context, *_):
    root = _load('kitting_perception.launch.py').vision_dir()
    # 카드 인식 노드가 카드 기준 그림을 찾는 곳. 기존 launch 는 이 값을 정하지 않아 직접 export 해야 했다.
    os.environ.setdefault('GLR_VISION_DIR', root)
    os.environ.setdefault('GLR_CARDS_DIR', os.path.join(root, 'cards'))
    cmd = ['python3', os.path.join(root, 'kitting', 'process_launcher.py'), '--with-skewer']
    if LaunchConfiguration('plan_only').perform(context) != 'false':
        cmd.append('--plan-only')
    return [ExecuteProcess(cmd=cmd, cwd=root, additional_env={'PYTHONNOUSERSITE': '1', 'PYTHONUNBUFFERED': '1'},
                           name='process_launcher', output='screen', emulate_tty=True)]


def _webcam(context, *_):
    root = _load('kitting_perception.launch.py').vision_dir()
    return [ExecuteProcess(cmd=['python3', os.path.join(root, 'webcam_view.py')], cwd=root,
                           additional_env={'PYTHONNOUSERSITE': '1', 'FR5_WEBCAM_MARKS': 'side'},
                           name='webcam_view', output='screen', emulate_tty=True)]


def generate_launch_description():
    root = _load('kitting_perception.launch.py').vision_dir()
    os.environ.setdefault('GLR_VISION_DIR', root)
    os.environ.setdefault('GLR_CARDS_DIR', os.path.join(root, 'cards'))
    # 카메라 PC(D435)는 다른 컴퓨터다. 원본 영상(컬러·깊이)이 아니라 압축 영상만 받는다. 빠지면 네트워크가 막혀 FR5 카메라가 끊긴다.
    os.environ.setdefault('FR5_COMPRESSED', '1')
    return LaunchDescription([
        DeclareLaunchArgument('plan_only', default_value='true',
                              description='true 면 시작 버튼을 받아도 계획만 한다. false 일 때만 실제로 움직인다'),
        DeclareLaunchArgument('webcam', default_value='true', description='꼬치용 웹캠 화면 프로그램을 켠다'),
        DeclareLaunchArgument('fr5_server', default_value='false', description='true 면 FR5 상주 서버도 켠다'),
        OpaqueFunction(function=_load('manipulator.launch.py')._fr5_server),
        IncludeLaunchDescription(PythonLaunchDescriptionSource(os.path.join(HERE, 'kitting_perception.launch.py'))),
        OpaqueFunction(function=_webcam, condition=IfCondition(LaunchConfiguration('webcam'))),
        OpaqueFunction(function=_launcher),
    ])
