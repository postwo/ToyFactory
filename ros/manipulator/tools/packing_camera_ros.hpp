#pragma once

// packing_tool 이 ROS 2 압축 영상(sensor_msgs/CompressedImage)을 카메라처럼 읽게 한다.
//
// D435 를 다른 PC(또는 realsense2_camera 노드)가 맡고 있으면 이 PC 에서 /dev/video* 로 열 수 없다.
// 그때 --camera-topic 으로 압축 영상 토픽을 주면 이것을 쓴다. ROS_DOMAIN_ID 는 실행한 셸의 값을 쓴다.
//
// ROS 없이 빌드하면(rclcpp 나 sensor_msgs 를 못 찾으면) 만들 때 예외를 던진다.

#include <memory>
#include <string>

#include <opencv2/core.hpp>

namespace fr5 {

class RosImageSource {
 public:
  // 토픽을 구독하고 첫 영상을 timeout_ms 까지 기다린다. 못 받으면 예외.
  RosImageSource(const std::string& topic, int timeout_ms);
  ~RosImageSource();

  RosImageSource(const RosImageSource&) = delete;
  RosImageSource& operator=(const RosImageSource&) = delete;

  // 다음 영상 한 장을 BGR 로 받는다. timeout_ms 안에 새 영상이 없거나 풀 수 없으면 false.
  // fresh=true 면 부른 뒤에 도착한 영상만 쓴다 (로봇이 멈춘 뒤의 영상으로 판정하기 위해,
  // 전송 지연을 생각해 부른 뒤 두 번째로 도착한 영상을 쓴다).
  bool Read(cv::Mat& bgr, bool fresh, int timeout_ms);

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

// 컬러에 정렬된 뎁스(sensor_msgs/Image 16UC1, mm)와 그 카메라 정보를 함께 받는다.
// 덮은 뒤 뚜껑 윗면의 틈·기울기를 잴 때 쓴다 (packing_tool closure).
struct DepthIntrinsics {
  double fx = 0, fy = 0, cx = 0, cy = 0;
  int width = 0, height = 0;
};

class RosDepthSource {
 public:
  // 두 토픽을 구독하고 첫 뎁스·카메라 정보를 timeout_ms 까지 기다린다. 못 받으면 예외.
  RosDepthSource(const std::string& depth_topic, const std::string& info_topic, int timeout_ms);
  ~RosDepthSource();

  RosDepthSource(const RosDepthSource&) = delete;
  RosDepthSource& operator=(const RosDepthSource&) = delete;

  // 부른 뒤에 도착한 뎁스 한 장 (CV_16UC1, mm). timeout_ms 안에 없으면 false.
  bool Read(cv::Mat& depth_mm, int timeout_ms);
  DepthIntrinsics intrinsics() const;

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace fr5
