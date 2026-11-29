#include "fr5_ports.hpp"

#include <chrono>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <thread>
#include <opencv2/imgcodecs.hpp>
#include <stdexcept>

#include "sdk_check.hpp"

namespace insert {
namespace {

constexpr double kArriveMm = 2.0;
constexpr int kPathSamples = 20;
constexpr int kFramesPerLook = 7;

DescPose ToDesc(const Tcp& t) { return DescPose(t.x, t.y, t.z, t.rx, t.ry, t.rz); }

void Require(bool ok, const char* what) {
  if (!ok) throw std::runtime_error(std::string(what) + " 실패");
}

}  // namespace

Tcp Fr5Arm::Current() {
  fr5::TaughtPose now;
  Require(motion_.ReadCurrent(now), "현재 자세 읽기");
  const DescPose& p = now.tcp;
  return {p.tran.x, p.tran.y, p.tran.z, p.rpy.rx, p.rpy.ry, p.rpy.rz};
}

void Fr5Arm::CheckArrived(const Tcp& target) {
  const Tcp now = Current();
  if (std::hypot(now.x - target.x, std::hypot(now.y - target.y, now.z - target.z)) > kArriveMm)
    throw std::runtime_error("목표에 도착하지 않았습니다");
}

void Fr5Arm::RequireNoFault(const char* when) {
  ROBOT_STATE_PKG state{};
  Require(fr5::Check("GetRobotRealTimeState", robot_.GetRobotRealTimeState(&state)), "상태 읽기");
  if (state.main_code != 0 || state.sub_code != 0)
    throw std::runtime_error(std::string(when) + " 컨트롤러 고장 " + std::to_string(state.main_code) + "/" +
                             std::to_string(state.sub_code) + ". 지우지 않고 멈춥니다");
}

void Fr5Arm::Line(const Tcp& target, int vel_percent) {
  RequireNoFault("이동 전");
  Require(motion_.MoveLinearTo(ToDesc(target), vel_percent), "직선 이동");
  RequireNoFault("이동 후");
  CheckArrived(target);
}

void Fr5Arm::Joint(const Tcp& target, const std::string& reference_pose, double min_z, int vel_percent) {
  const fr5::TaughtPose* reference = poses_.Find(reference_pose);
  if (!reference) throw std::runtime_error("기준 자세가 없습니다: " + reference_pose);
  fr5::TaughtPose now, goal;
  Require(motion_.ReadCurrent(now), "현재 자세 읽기");
  goal.name = "insert_target";
  goal.tcp = ToDesc(target);
  DescPose desc = goal.tcp;
  JointPos ref = reference->joints;
  Require(fr5::Check("GetInverseKinRef", robot_.GetInverseKinRef(0, &desc, &ref, &goal.joints)), "역운동학");
  // 관절 보간 중간점의 TCP 높이를 컨트롤러 정기구학으로 확인한다 (움직이기 전)
  for (int k = 1; k <= kPathSamples; ++k) {
    JointPos j;
    for (int i = 0; i < 6; ++i)
      j.jPos[i] = now.joints.jPos[i] + (goal.joints.jPos[i] - now.joints.jPos[i]) * k / kPathSamples;
    DescPose p;
    Require(fr5::Check("GetForwardKin", robot_.GetForwardKin(&j, &p)), "정기구학");
    if (p.tran.z < min_z) throw std::runtime_error("관절 이동 경로가 허용 높이보다 낮아집니다. 움직이지 않았습니다");
  }
  RequireNoFault("이동 전");
  Require(motion_.MoveTo(goal, vel_percent), "관절 이동");
  RequireNoFault("이동 후");
  CheckArrived(target);
}

void Fr5Gripper::Open() { Require(gripper_.MoveAndWait(100), "그리퍼 열기"); }

bool Fr5Gripper::Close() { return gripper_.MoveAndWait(0) && Holding(); }

bool Fr5Gripper::Holding() {
  int position = 0, state = 0;
  Require(gripper_.ReadSettled(position, state), "그리퍼 상태 읽기");
  return state == fr5::kObjectCaught;
}

WebcamCamera::WebcamCamera(const Recipe& recipe, std::string save_dir)
    : recipe_(recipe), save_dir_(std::move(save_dir)) {
  const Camera& c = recipe.camera;
  if (!c.frame_file.empty()) {  // 보기 창(ros/vision/webcam_view.py)이 쓰는 파일을 읽는다
    NextFileFrame();
    return;
  }
  capture_.open(c.device, cv::CAP_V4L2);
  if (!capture_.isOpened()) throw std::runtime_error("웹캠을 열지 못했습니다 (다른 창이 쓰는지 확인): " + c.device);
  capture_.set(cv::CAP_PROP_FOURCC, cv::VideoWriter::fourcc('M', 'J', 'P', 'G'));
  capture_.set(cv::CAP_PROP_FRAME_WIDTH, c.width);
  capture_.set(cv::CAP_PROP_FRAME_HEIGHT, c.height);
  // 자동 초점은 초점이 바뀔 때 화면 배율이 변해 위치 측정이 수 px 흔들린다. 반드시 끈다
  if (!capture_.set(cv::CAP_PROP_AUTOFOCUS, 0) || !capture_.set(cv::CAP_PROP_FOCUS, c.focus))
    throw std::runtime_error("웹캠 초점을 고정하지 못했습니다");
  cv::Mat warmup;
  for (int i = 0; i < 30; ++i) capture_.read(warmup);
}

cv::Mat WebcamCamera::NextFileFrame() {
  const std::string& path = recipe_.camera.frame_file;
  const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(8);
  while (std::chrono::steady_clock::now() < deadline) {
    std::error_code error;
    const auto time = std::filesystem::last_write_time(path, error);
    const long long stamp = error ? 0 : time.time_since_epoch().count();
    if (stamp != 0 && stamp != file_time_) {
      const bool first = file_time_ == 0;
      file_time_ = stamp;
      const cv::Mat frame = cv::imread(path);
      if (!first && !frame.empty()) return frame;  // 처음 본 파일은 예전 것일 수 있다
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(50));
  }
  throw std::runtime_error("카메라 보기 창이 새 화면을 쓰지 않습니다: " + path);
}

cv::Mat WebcamCamera::Grab() {
  std::this_thread::sleep_for(std::chrono::milliseconds(600));  // 멈춘 뒤의 장면을 본다
  const bool from_file = !recipe_.camera.frame_file.empty();
  for (int i = 0; !from_file && i < 5; ++i) capture_.grab();  // 쌓여 있던 예전 장면을 버린다
  cv::Mat frame, sum;
  const int frames = from_file ? 4 : kFramesPerLook;
  for (int i = 0; i < frames; ++i) {
    if (from_file)
      frame = NextFileFrame();
    else if (!capture_.read(frame))
      throw std::runtime_error("웹캠 영상을 읽지 못했습니다");
    if (frame.cols != recipe_.camera.width || frame.rows != recipe_.camera.height)
      throw std::runtime_error("카메라 해상도가 설정과 다릅니다");
    cv::Mat one;
    frame.convertTo(one, CV_32FC3);
    sum = sum.empty() ? one : cv::Mat(sum + one);
  }
  cv::Mat mean;
  sum.convertTo(mean, CV_8UC3, 1.0 / frames);
  return mean;
}

Observation WebcamCamera::Analyze(const cv::Mat& bgr, const Recipe& recipe, const std::optional<Pixel>& near) {
  const RodHoleDetector detector(recipe.detector);
  const auto rod = detector.FindRod(bgr);
  if (!rod) throw std::runtime_error("화면에서 막대를 찾지 못했습니다");
  Observation seen{*rod, std::nullopt, 0.0};
  if (near) seen.hole = detector.FindHole(bgr, *near);
  return seen;
}

void WebcamCamera::MarkReference() { reference_ = Grab(); }

Observation WebcamCamera::Observe(const std::optional<Pixel>& near) {
  const cv::Mat frame = Grab();
  if (!save_dir_.empty()) cv::imwrite(save_dir_ + "/look_" + std::to_string(++count_) + ".jpg", frame);
  Observation seen = Analyze(frame, recipe_, near);
  if (!reference_.empty()) seen.deflection_px = RodHoleDetector(recipe_.detector).Deflection(reference_, frame);
  return seen;
}

bool ConsoleOperator::Confirm(const std::string& question) {
  std::cout << "\n[확인] " << question << "  (Enter = 진행, q = 중단): " << std::flush;
  std::string answer;
  if (!std::getline(std::cin, answer)) return false;  // 입력이 없는 환경에서는 진행하지 않는다
  return answer.empty();
}

void ConsoleOperator::Report(const std::string& message) { std::cout << "  " << message << std::endl; }

}  // namespace insert
