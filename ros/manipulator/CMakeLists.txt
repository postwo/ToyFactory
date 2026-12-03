# FR5 실물 제어 도구 모음 (그리퍼, 티칭 자세). 로봇 스크립트는 C++로 작성한다.
#
# 빌드:
#   cmake -S . -B build -DFAIRINO_SDK_DIR=<libfairino 폴더>
#   cmake --build build
# FAIRINO_SDK_DIR 은 include/ 와 lib/ 가 들어 있는 libfairino 폴더다. SDK는 저장소에 넣지 않는다.
cmake_minimum_required(VERSION 3.16)
project(manipulator_tools CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

# 장비마다 경로가 달라서 기본값을 두지 않는다 (CONVENTIONS.md 5.2절).
set(FAIRINO_SDK_DIR "" CACHE PATH "Fairino C++ SDK(libfairino) 폴더: include/ 와 lib/ 가 들어 있어야 함")
if(NOT FAIRINO_SDK_DIR)
  message(FATAL_ERROR "-DFAIRINO_SDK_DIR=<libfairino 폴더> 를 지정하세요.")
endif()

# SDK를 zip으로 풀면 libfairino.so, libfairino.so.2 가 심볼릭 링크가 아니라 글자만 든 파일이 되는 경우가 있다.
# 그래서 실제 라이브러리(libfairino.so.X.Y.Z)를 찾아 빌드 폴더 안에 링크를 새로 만들어 쓴다. SDK 폴더는 건드리지 않는다.
file(GLOB FAIRINO_REAL "${FAIRINO_SDK_DIR}/lib/libfairino.so.*.*.*")
if(NOT FAIRINO_REAL)
  message(FATAL_ERROR "libfairino.so.X.Y.Z 를 찾을 수 없습니다: ${FAIRINO_SDK_DIR}/lib")
endif()
list(GET FAIRINO_REAL 0 FAIRINO_REAL)
set(SDKLIB "${CMAKE_BINARY_DIR}/sdklib")
file(MAKE_DIRECTORY "${SDKLIB}")
file(CREATE_LINK "${FAIRINO_REAL}" "${SDKLIB}/libfairino.so.2" SYMBOLIC)
file(CREATE_LINK "${FAIRINO_REAL}" "${SDKLIB}/libfairino.so" SYMBOLIC)
set(FAIRINO_LIB "${SDKLIB}/libfairino.so")
message(STATUS "libfairino: ${FAIRINO_REAL}")

# 명령줄·환경 변수 해석에 Boost.Program_options 를 쓴다 (sudo apt install libboost-program-options-dev).
find_package(Boost REQUIRED COMPONENTS program_options)
# 과일별 자세 파일을 yaml-cpp 로 읽는다 (sudo apt install libyaml-cpp-dev).
find_package(yaml-cpp REQUIRED)

# 공통 라이브러리: 연결, 명령줄, 자세 저장, 이동, 그리퍼. 도구는 이 위에 얹는 얇은 실행 파일이다.
add_library(fr5_core STATIC
  src/robot_session.cpp
  src/command_line.cpp
  src/taught_pose.cpp
  src/pose_store.cpp
  src/motion_controller.cpp
  src/gripper_controller.cpp
  src/skewer_plan.cpp
  src/skewer_recipe.cpp
  src/run_logger.cpp
  src/server_link.cpp
  src/state_stream.cpp)
target_include_directories(fr5_core PUBLIC "${FAIRINO_SDK_DIR}/include" src)
target_compile_options(fr5_core PRIVATE -Wall -Wextra)
target_link_libraries(fr5_core PUBLIC "${FAIRINO_LIB}" Boost::program_options yaml-cpp pthread)

# 패킹 판정 라이브러리와 스티커 추적기. BUILD_PACKING_PREVIEW=OFF 면 OpenCV 없이 빌드되고,
# 카메라가 필요한 packing_alignment_preview·packing_tool 은 빠진다.
add_subdirectory(src/packing)

# 카메라 보정 삽입(insert_tool). OpenCV 가 없으면 빼고 빌드한다.
enable_testing()

# 패킹 판정·기준 파일 (OpenCV 가 있으면 스티커 2개 추적까지) 시험. 로봇과 카메라는 쓰지 않는다.
add_executable(packing_test test/packing_test.cpp)
target_compile_options(packing_test PRIVATE -Wall -Wextra)
if(TARGET packing_tracker)
  target_link_libraries(packing_test PRIVATE packing_tracker)
  target_compile_definitions(packing_test PRIVATE PACKING_TEST_TRACKER)
else()
  target_link_libraries(packing_test PRIVATE packing_logic)
endif()
add_test(NAME packing_test COMMAND packing_test)

# 상주 서버의 상태 발행(관절·그리퍼를 트윈 브리지로) 시험. 로봇·SDK 를 쓰지 않는다.
add_executable(state_stream_test test/state_stream_test.cpp src/state_stream.cpp)
target_include_directories(state_stream_test PRIVATE src)
target_compile_options(state_stream_test PRIVATE -Wall -Wextra)
target_link_libraries(state_stream_test PRIVATE pthread)
add_test(NAME state_stream_test COMMAND state_stream_test)
find_package(OpenCV QUIET COMPONENTS core imgproc imgcodecs videoio)
if(OpenCV_FOUND)
  add_subdirectory(src/insert)
endif()

foreach(tool gripper_tool pose_tool nudge_tool pick_tool tray_pick_tool skewer_tool)
  add_executable(${tool} tools/${tool}.cpp)
  target_compile_options(${tool} PRIVATE -Wall -Wextra)
  target_link_libraries(${tool} PRIVATE fr5_core)
  set_target_properties(${tool} PROPERTIES BUILD_RPATH "${SDKLIB}")
endforeach()

# 하강 경로 판단을 packing_logic 과 공유한다 (안전 범위를 한 곳에 둔다).
target_link_libraries(nudge_tool PRIVATE packing_logic)

# 상주 서버: 한 번 접속해 두고 위 도구 넷을 같은 접속으로 부른다 (접속 한 번이 약 4 초라서). tools/fr5_server.cpp 설명.
# 도구 소스를 그대로 넣고 FR5_SERVER_BUILD 로 각 도구의 main 을 <이름>_main 으로 바꾼다 (src/tool_main.hpp).
add_executable(fr5_server tools/fr5_server.cpp tools/pose_tool.cpp tools/nudge_tool.cpp tools/tray_pick_tool.cpp
               tools/gripper_tool.cpp)
target_compile_definitions(fr5_server PRIVATE FR5_SERVER_BUILD)
target_compile_options(fr5_server PRIVATE -Wall -Wextra)
target_link_libraries(fr5_server PRIVATE fr5_core packing_logic)
set_target_properties(fr5_server PROPERTIES BUILD_RPATH "${SDKLIB}")

# 하강·촬영·밀림 판정을 한 흐름으로 돌리는 도구. 로봇과 카메라를 함께 쓴다.
#
# ROS 2 가 있으면 진행 상태를 발행한다 (--ros). 없으면 packing_ros.cpp 가 껍데기로 컴파일되어
# 그대로 빌드된다 — 카메라와 SDK 만 있는 PC 에서도 도구를 쓸 수 있어야 하기 때문이다.
find_package(rclcpp QUIET)
find_package(glr_interfaces QUIET)
find_package(std_msgs QUIET)

# gripper_tool 과 그 소스를 품은 fr5_server 도 --ros 로 보고한다.
foreach(target gripper_tool fr5_server)
  target_sources(${target} PRIVATE tools/packing_ros.cpp)
  target_link_libraries(${target} PRIVATE packing_logic)
  if(rclcpp_FOUND AND glr_interfaces_FOUND AND std_msgs_FOUND)
    target_compile_definitions(${target} PRIVATE TOYFACTORY_WITH_ROS)
    target_link_libraries(${target} PRIVATE rclcpp::rclcpp ${glr_interfaces_TARGETS} ${std_msgs_TARGETS})
  elseif(rclcpp_FOUND AND std_msgs_FOUND)
    target_compile_definitions(${target} PRIVATE TOYFACTORY_WITH_ROS_REPORT)
    target_link_libraries(${target} PRIVATE rclcpp::rclcpp ${std_msgs_TARGETS})
  endif()
endforeach()

if(rclcpp_FOUND AND glr_interfaces_FOUND AND std_msgs_FOUND)
  message(STATUS "packing_tool: ROS 발행 켬 (rclcpp, glr_interfaces)")
else()
  message(STATUS "packing_tool: /packing_status 발행 끔 (rclcpp 또는 glr_interfaces 없음)")
endif()

if(TARGET packing_tracker)
  add_executable(packing_tool tools/packing_tool.cpp tools/packing_ros.cpp tools/packing_camera_ros.cpp)
  target_compile_options(packing_tool PRIVATE -Wall -Wextra)
  target_link_libraries(packing_tool PRIVATE fr5_core packing_tracker ${OpenCV_LIBS})
  # ROS 압축 영상을 카메라로 읽는다 (--camera-topic). D435 를 다른 PC·노드가 맡고 있을 때 쓴다.
  # 발행(--ros)과 달리 glr_interfaces 는 필요 없다.
  find_package(sensor_msgs QUIET)
  if(rclcpp_FOUND AND sensor_msgs_FOUND)
    message(STATUS "packing_tool: ROS 영상 입력 켬 (--camera-topic)")
    target_compile_definitions(packing_tool PRIVATE TOYFACTORY_WITH_ROS_CAMERA)
    target_link_libraries(packing_tool PRIVATE rclcpp::rclcpp ${sensor_msgs_TARGETS})
  else()
    message(STATUS "packing_tool: ROS 영상 입력 끔 (rclcpp 또는 sensor_msgs 없음)")
  endif()
  set_target_properties(packing_tool PROPERTIES BUILD_RPATH "${SDKLIB}")
  if(rclcpp_FOUND AND glr_interfaces_FOUND AND std_msgs_FOUND)
    target_compile_definitions(packing_tool PRIVATE TOYFACTORY_WITH_ROS)
    target_link_libraries(packing_tool PRIVATE rclcpp::rclcpp
                          ${glr_interfaces_TARGETS} ${std_msgs_TARGETS})
  elseif(rclcpp_FOUND AND std_msgs_FOUND)
    # glr_interfaces 가 없어도 화면용 /packing/report(JSON) 는 보낸다.
    message(STATUS "packing_tool: /packing/report 만 발행 (glr_interfaces 없음)")
    target_compile_definitions(packing_tool PRIVATE TOYFACTORY_WITH_ROS_REPORT)
    target_link_libraries(packing_tool PRIVATE rclcpp::rclcpp ${std_msgs_TARGETS})
  endif()
endif()
