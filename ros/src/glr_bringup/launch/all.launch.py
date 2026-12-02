"""PC1 전체 실행: 메인 서버(+LIMO 도메인), 카메라 서버, 제어.

사용: ros2 launch glr_bringup all.launch.py mock:=true
서버 단독 실행은 only:=main|camera|control. 제어만 켤 때는 control.launch.py, FR5 는 manipulator.launch.py.
"""
import os

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def load_config(name):
    """glr_bringup/config 의 yaml 하나를 읽는다 (manipulator.launch.py 도 쓴다)."""
    path = os.path.join(get_package_share_directory('glr_bringup'), 'config', name)
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f)


def is_mock(context, cfg):
    """mock:=true, 환경 변수 GLR_MOCK=1, system.yaml 의 mock 중 하나라도 켜져 있으면 mock."""
    return (LaunchConfiguration('mock').perform(context) == 'true'
            or os.environ.get('GLR_MOCK') == '1' or bool(cfg.get('mock')))


def _setup(context, *_):
    cfg = load_config('system.yaml')
    mock = is_mock(context, cfg)
    only = LaunchConfiguration('only').perform(context)
    d = cfg['domains']
    ctrl_dom = int(os.environ.get('GLR_DOMAIN_CONTROL', d['mock_control' if mock else 'control']))
    limo_dom = int(os.environ.get('GLR_DOMAIN_ROBOT', d['mock_limo' if mock else 'limo']))
    nodes = {
        # 메인 서버는 두 도메인을 직접 열므로 ROS_DOMAIN_ID 를 주지 않는다 (GLR_MOCK 로 mock 전달).
        'main': Node(package='glr_main_server', executable='main_server_node',
                     additional_env={'GLR_MOCK': '1' if mock else '0'}),
        # 손-눈 보정 파일: 환경 변수 GLR_HANDEYE (없으면 카메라 서버가 소스 트리의 ros/vision/handeye.json 을 찾는다)
        'camera': Node(package='glr_camera_server', executable='camera_server_node',
                       parameters=[{'mock': mock, 'handeye_json': os.environ.get('GLR_HANDEYE', '')}], additional_env={'ROS_DOMAIN_ID': str(ctrl_dom)}),
        # 가짜 LIMO 는 mock 에서만 띄운다 (실제 LIMO 는 LIMO 본체에서 실행).
        **({'limo': Node(package='glr_main_server', executable='mock_limo_node',
                         additional_env={'ROS_DOMAIN_ID': str(limo_dom)})} if mock else {}),
        # 실제 LIMO 는 /limo_state 를 내지 않아, LIMO 의 기존 토픽으로 상태를 추정해 이 PC 에서 내준다 (LIMO 코드는 바꾸지 않음).
        **({} if mock else {'limo_bridge': Node(package='glr_main_server', executable='limo_state_bridge',
                                                additional_env={'ROS_DOMAIN_ID': str(limo_dom)})}),
        'control': Node(package='glr_control', executable='control_node',
                        parameters=[{'mock': mock}], additional_env={'ROS_DOMAIN_ID': str(ctrl_dom)}),
    }
    return [n for k, n in nodes.items() if only in ('all', k)]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('mock', default_value='false'),
        DeclareLaunchArgument('only', default_value='all', description='all|main|camera|control|limo(mock 전용)|limo_bridge(실물 LIMO 상태 추정)'),
        OpaqueFunction(function=_setup),
    ])
