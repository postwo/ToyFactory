cmake_minimum_required(VERSION 3.8)
project(glr_interfaces)
find_package(ament_cmake REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(rosidl_default_generators REQUIRED)
rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/Health.msg"
  "msg/Detection.msg"
  "msg/DetectionArray.msg"
  "msg/CardOrder.msg"
  "msg/LidState.msg"
  "msg/BoxPose.msg"
  "msg/PackingStatus.msg"
  "action/ExecuteSkill.action"
  DEPENDENCIES std_msgs geometry_msgs builtin_interfaces)
ament_export_dependencies(rosidl_default_runtime)
ament_package()
