"""FR5 집기 경로 계획 (로봇 연결 없음): move_group + 가짜 관절 상태 + plan_pick, 선택으로 RViz.

  ros2 launch glr_arm plan.launch.py fruit:=all rviz:=true
실물 토픽과 섞이지 않게 ROS_DOMAIN_ID 를 따로 주고 실행한다 (예: 42).
"""
import math
import os

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, TimerAction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from moveit_configs_utils import MoveItConfigsBuilder


def generate_launch_description():
    share = get_package_share_directory("glr_arm")
    cell_file = os.path.join(share, "config", "cell.yaml")
    with open(cell_file) as f:
        cell = yaml.safe_load(f)["plan_pick"]["ros__parameters"]
    start = {f"zeros.j{i + 1}": math.radians(v) for i, v in enumerate(cell["start_joints_deg"])}

    moveit = (MoveItConfigsBuilder("fairino5_v6_robot", package_name="glr_arm")
              .robot_description(file_path="urdf/fr5_cell.urdf.xacro")
              .robot_description_semantic(file_path="config/fr5_cell.srdf")
              .robot_description_kinematics(file_path="config/kinematics.yaml")
              .joint_limits(file_path="config/joint_limits.yaml")
              .pilz_cartesian_limits(file_path="config/pilz_cartesian_limits.yaml")
              .planning_pipelines(default_planning_pipeline="ompl",
                                  pipelines=["ompl", "pilz_industrial_motion_planner"])
              .to_moveit_configs())

    return LaunchDescription([
        DeclareLaunchArgument("fruit", default_value="all"),
        DeclareLaunchArgument("rviz", default_value="false"),
        DeclareLaunchArgument("out_dir", default_value="plans"),
        Node(package="robot_state_publisher", executable="robot_state_publisher",
             parameters=[moveit.robot_description]),
        Node(package="joint_state_publisher", executable="joint_state_publisher",
             parameters=[moveit.robot_description, start]),
        # allow_trajectory_execution=False: 이 구성에서는 execute 를 불러도 아무것도 나가지 않는다
        Node(package="moveit_ros_move_group", executable="move_group", output="log",
             parameters=[moveit.to_dict(), {"allow_trajectory_execution": False}]),
        Node(package="rviz2", executable="rviz2", output="log",
             condition=IfCondition(LaunchConfiguration("rviz")),
             arguments=["-d", os.path.join(share, "config", "plan.rviz")],
             parameters=[moveit.robot_description, moveit.robot_description_semantic,
                         moveit.robot_description_kinematics, moveit.planning_pipelines]),
        TimerAction(period=6.0, actions=[
            Node(package="glr_arm", executable="plan_pick", output="screen",
                 parameters=[cell_file, moveit.robot_description, moveit.robot_description_semantic,
                             moveit.robot_description_kinematics, moveit.joint_limits,
                             {"fruit": LaunchConfiguration("fruit"), "out_dir": LaunchConfiguration("out_dir")}]),
        ]),
    ])
