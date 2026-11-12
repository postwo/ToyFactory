cmake_minimum_required(VERSION 3.8)
project(limo_line_tracer)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(cv_bridge REQUIRED)
find_package(limo_msgs REQUIRED)
find_package(OpenCV REQUIRED)

add_executable(line_tracer_node src/line_tracer_node.cpp)

target_include_directories(line_tracer_node PRIVATE ${OpenCV_INCLUDE_DIRS})
target_link_libraries(line_tracer_node ${OpenCV_LIBS})

ament_target_dependencies(line_tracer_node
  rclcpp
  sensor_msgs
  cv_bridge
  limo_msgs)

install(TARGETS line_tracer_node
  DESTINATION lib/${PROJECT_NAME})

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  ament_lint_auto_find_test_dependencies()
endif()

ament_package()
