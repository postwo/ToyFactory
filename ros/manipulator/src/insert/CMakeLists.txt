# 카메라 보정 삽입: 판단·영상·순서(insert_core)와 실물 연결(insert_tool)을 나눈다.
add_library(insert_core STATIC alignment.cpp detector.cpp recipe.cpp insert_task.cpp below_view.cpp)
target_include_directories(insert_core PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}" ${OpenCV_INCLUDE_DIRS})
target_compile_options(insert_core PRIVATE -Wall -Wextra)
target_link_libraries(insert_core PUBLIC fr5_core ${OpenCV_LIBS})

add_executable(insert_tool "${PROJECT_SOURCE_DIR}/tools/insert_tool.cpp" fr5_ports.cpp)
target_compile_options(insert_tool PRIVATE -Wall -Wextra)
target_link_libraries(insert_tool PRIVATE insert_core)
set_target_properties(insert_tool PROPERTIES BUILD_RPATH "${SDKLIB}"
                      RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")

add_executable(insert_test "${PROJECT_SOURCE_DIR}/test/insert_test.cpp")
target_compile_options(insert_test PRIVATE -Wall -Wextra)
target_link_libraries(insert_test PRIVATE insert_core)
set_target_properties(insert_test PROPERTIES BUILD_RPATH "${SDKLIB}")
add_test(NAME insert_test COMMAND insert_test "${PROJECT_SOURCE_DIR}")

# 아래보기 웹캠 삽입 (servo_tool)
add_executable(servo_tool "${PROJECT_SOURCE_DIR}/tools/servo_tool.cpp" fr5_ports.cpp)
target_compile_options(servo_tool PRIVATE -Wall -Wextra)
target_link_libraries(servo_tool PRIVATE insert_core)
set_target_properties(servo_tool PROPERTIES BUILD_RPATH "${SDKLIB}"
                      RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")

add_executable(servo_test "${PROJECT_SOURCE_DIR}/test/servo_test.cpp")
target_compile_options(servo_test PRIVATE -Wall -Wextra)
target_link_libraries(servo_test PRIVATE insert_core)
set_target_properties(servo_test PROPERTIES BUILD_RPATH "${SDKLIB}")
add_test(NAME servo_test COMMAND servo_test "${PROJECT_SOURCE_DIR}")
