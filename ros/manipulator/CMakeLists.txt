# FR5 실물 매니퓰레이터 전용 도구 (읽기 전용). 로봇 스크립트는 C++로 작성한다.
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

foreach(tool connect_test state_monitor)
  add_executable(${tool} src/${tool}.cpp)
  target_include_directories(${tool} PRIVATE "${FAIRINO_SDK_DIR}/include" src)
  target_compile_options(${tool} PRIVATE -Wall -Wextra)
  target_link_libraries(${tool} PRIVATE "${FAIRINO_LIB}" pthread)
  set_target_properties(${tool} PROPERTIES BUILD_RPATH "${SDKLIB}")
endforeach()
