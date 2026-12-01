from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.substitutions import PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

# 실물 LIMO 주행에 필요한 걸 한 번에 띄운다. 기존에는 터미널 4개로 나눠 실행했다:
#   1) ros2 launch wego teleop_launch.py   (limo_base + 카메라 + lidar + EKF, ~/wego_ws)
#   2) ros2 run limo_line_tracer line_tracer_node
#   3) ros2 run limo_station station_node
#   4) ros2 run limo_state_machine state_machine_node
# 이 launch 파일 하나(ros2 launch limo_bringup real_launch.py)로 대체한다.
#
# 주의: wego 패키지는 이 리포(glr_ws) 밖, 로봇에 이미 있는 ~/wego_ws에서 온다 - 실행 전
# ~/wego_ws/install/setup.bash까지 source돼 있어야 FindPackageShare('wego')가 풀린다.


def generate_launch_description():
    camera_params = PathJoinSubstitution(
        [FindPackageShare('limo_bringup'), 'config', 'camera.yaml']
    )

    hardware_bringup = IncludeLaunchDescription(
        PathJoinSubstitution(
            [FindPackageShare('wego'), 'launch', 'teleop_launch.py']
        )
    )

    line_tracer_node = Node(
        package='limo_line_tracer',
        executable='line_tracer_node',
        name='limo_line_tracer_node',
        output='screen',
        parameters=[camera_params],
    )

    station_node = Node(
        package='limo_station',
        executable='station_node',
        name='limo_station_node',
        output='screen',
        parameters=[camera_params],
    )

    state_machine_node = Node(
        package='limo_state_machine',
        executable='state_machine_node',
        name='limo_state_machine_node',
        output='screen',
    )

    return LaunchDescription([
        hardware_bringup,
        line_tracer_node,
        station_node,
        state_machine_node,
    ])
