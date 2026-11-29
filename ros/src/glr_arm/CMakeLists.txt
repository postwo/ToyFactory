cmake_minimum_required(VERSION 3.16)
project(glr_arm CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(moveit_ros_planning_interface REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(shape_msgs REQUIRED)
find_package(moveit_msgs REQUIRED)

add_executable(plan_pick src/plan_pick.cpp)
target_compile_options(plan_pick PRIVATE -Wall -Wextra)
ament_target_dependencies(plan_pick rclcpp moveit_ros_planning_interface geometry_msgs shape_msgs moveit_msgs)

install(TARGETS plan_pick DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY urdf config launch DESTINATION share/${PROJECT_NAME})
ament_package()
