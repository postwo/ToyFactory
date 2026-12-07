cmake_minimum_required(VERSION 3.16)
# 카메라만 있는 PC 에서 단독으로 빌드할 수 있고, ros/manipulator 빌드에서
# add_subdirectory 로 함께 빌드되기도 한다.
if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
  project(toyfactory_packing LANGUAGES CXX)
endif()

# 판정 라이브러리: 카메라도 SDK도 필요 없다 (정렬 판단, 하강 단계, 밀림 감시, 기준 파일).
add_library(packing_logic STATIC packing_logic.cpp packing_reference.cpp packing_report.cpp)
target_compile_features(packing_logic PUBLIC cxx_std_17)
target_include_directories(packing_logic PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")

option(BUILD_PACKING_PREVIEW "Build the OpenCV sticker tracker and webcam preview" ON)
if(BUILD_PACKING_PREVIEW)
  find_package(OpenCV REQUIRED COMPONENTS core imgproc highgui videoio)

  # 스티커 추적: 미리보기와 packing_tool 이 같은 추적기를 쓴다.
  add_library(packing_tracker STATIC packing_tracker.cpp)
  target_link_libraries(packing_tracker PUBLIC packing_logic ${OpenCV_LIBS})
  target_include_directories(packing_tracker PUBLIC ${OpenCV_INCLUDE_DIRS})

  add_executable(packing_alignment_preview packing_alignment_preview.cpp)
  target_link_libraries(packing_alignment_preview PRIVATE packing_tracker)
endif()
