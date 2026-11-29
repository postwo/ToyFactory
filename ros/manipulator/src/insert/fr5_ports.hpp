// 삽입 창구의 실물 구현: FR5 팔·그리퍼(기존 MotionController, GripperController 재사용), 고정 웹캠, 콘솔.
#pragma once
#include <opencv2/videoio.hpp>
#include <string>

#include "detector.hpp"
#include "gripper_controller.hpp"
#include "motion_controller.hpp"
#include "pose_store.hpp"
#include "ports.hpp"
#include "recipe.hpp"

namespace insert {

class Fr5Arm : public IArm {
 public:
  Fr5Arm(FRRobot& robot, fr5::MotionController& motion, const fr5::PoseStore& poses)
      : robot_(robot), motion_(motion), poses_(poses) {}
  Tcp Current() override;
  void Line(const Tcp& target, int vel_percent) override;
  void Joint(const Tcp& target, const std::string& reference_pose, double min_z, int vel_percent) override;

 private:
  void CheckArrived(const Tcp& target);
  // 컨트롤러 고장이 있으면 던진다. MotionController 는 남은 오류를 지우고 움직이므로 부르기 전에 막아야 한다.
  void RequireNoFault(const char* when);
  FRRobot& robot_;
  fr5::MotionController& motion_;
  const fr5::PoseStore& poses_;
};

class Fr5Gripper : public IGripper {
 public:
  explicit Fr5Gripper(fr5::GripperController& gripper) : gripper_(gripper) {}
  void Open() override;
  bool Close() override;
  bool Holding() override;

 private:
  fr5::GripperController& gripper_;
};

class WebcamCamera : public ICamera {
 public:
  // save_dir 가 비어 있지 않으면 본 화면을 번호를 붙여 저장한다.
  WebcamCamera(const Recipe& recipe, std::string save_dir);
  void MarkReference() override;
  Observation Observe(const std::optional<Pixel>& near) override;
  // 저장한 사진 한 장을 분석한다 (카메라 없이 확인할 때).
  static Observation Analyze(const cv::Mat& bgr, const Recipe& recipe, const std::optional<Pixel>& near);

 private:
  cv::Mat Grab();
  cv::Mat NextFileFrame();
  const Recipe& recipe_;
  std::string save_dir_;
  cv::VideoCapture capture_;
  cv::Mat reference_;
  long long file_time_ = 0;
  int count_ = 0;
};

class ConsoleOperator : public IOperator {
 public:
  bool Confirm(const std::string& question) override;
  void Report(const std::string& message) override;
};

}  // namespace insert
