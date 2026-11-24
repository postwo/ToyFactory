cmake_minimum_required(VERSION 3.16)
project(toyfactory_packing LANGUAGES CXX)

add_library(packing_logic STATIC packing_logic.cpp)
target_compile_features(packing_logic PUBLIC cxx_std_17)
target_include_directories(packing_logic PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")

option(BUILD_PACKING_PREVIEW "Build the OpenCV webcam preview" ON)
if(BUILD_PACKING_PREVIEW)
  find_package(OpenCV REQUIRED COMPONENTS core imgproc highgui videoio)
  add_executable(packing_alignment_preview packing_alignment_preview.cpp)
  target_include_directories(packing_alignment_preview PRIVATE ${OpenCV_INCLUDE_DIRS})
  target_link_libraries(packing_alignment_preview PRIVATE packing_logic ${OpenCV_LIBS})
endif()
