"""PC1 제어 노드만 실행 (all.launch.py 의 only:=control).

사용: ros2 launch glr_bringup control.launch.py mock:=true
"""
import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    all_launch = os.path.join(os.path.dirname(__file__), 'all.launch.py')
    return LaunchDescription([
        DeclareLaunchArgument('mock', default_value='false'),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(all_launch),
            launch_arguments={'mock': LaunchConfiguration('mock'), 'only': 'control'}.items()),
    ])
