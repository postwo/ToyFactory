// 아래보기 웹캠으로 맞추며 잡고 있는 과일을 꼬챙이에 넣는다 (insert 는 로봇이 움직인다!).
//
//   baseline --skewer 1 [--reset]          빈 막대 화면을 확인한다. 기준이 없거나 --reset 이면 새로 저장
//
// plan 과 insert 는 공정 시작 때 잰 꼬챙이 위치(ros/vision/rod_session.py measure)가 있어야 한다.
//   analyze  --skewer 1 --image a.jpg --z 200   저장한 사진의 구멍과 보정량 (로봇 연결 없음)
//   plan     --skewer 1                    설정과 하강 순서만 출력
//   insert   --skewer 1 --auto-mode --confirm-motion [--log run.csv]
//
// insert 는 과일을 잡고 꼬챙이 위 자세(z 195 ~ 235)에서 시작해 마지막 높이에서 멈춘다. 그리퍼는 열지 않는다.
// 로봇 접속은 한 곳만 되므로 fr5_server 와 웹 화면을 끈다. 카메라는 ros/vision/webcam_view.py 창을 켜 둔다.
// 가림 검사는 이동 전후에만 한다. 움직이는 동안 들어온 손은 막지 못하므로 비상정지를 손 닿는 곳에 둔다.
// 설정의 상대 경로는 실행 폴더(ros/manipulator) 기준이다.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <opencv2/imgcodecs.hpp>
#include <stdexcept>
#include <thread>

#include "below_view.hpp"
#include "command_line.hpp"
#include "fr5_ports.hpp"
#include "robot_session.hpp"

namespace {

using std::chrono::milliseconds;
constexpr int kFrames = 5;
constexpr double kStaleSeconds = 3.0;

// 보기 창이 쓰는 파일에서 새 화면을 읽는다. 갱신이 멈췄으면 빈 Mat.
cv::Mat NextFrame(const std::string& path, std::filesystem::file_time_type& last) {
  const auto deadline = std::chrono::steady_clock::now() + std::chrono::duration<double>(kStaleSeconds);
  while (std::chrono::steady_clock::now() < deadline) {
    std::error_code error;
    const auto time = std::filesystem::last_write_time(path, error);
    if (!error && time != last) {
      const bool first = last == std::filesystem::file_time_type{};
      last = time;
      const cv::Mat frame = cv::imread(path);
      if (!first && !frame.empty()) return frame;  // 처음 본 파일은 예전 것일 수 있다
    }
    std::this_thread::sleep_for(milliseconds(40));
  }
  return {};
}

class FileCamera : public insert::IBelowCamera {
 public:
  FileCamera(const insert::BelowSettings& settings, const insert::BelowSkewer& skewer)
      : s_(settings), k_(skewer), reference_(cv::imread(settings.reference_image)) {
    if (reference_.empty()) throw std::runtime_error("기준 화면이 없습니다. 먼저 servo_tool baseline 을 실행하세요");
  }

  std::string Blocked() override {
    const cv::Mat frame = NextFrame(s_.frame_file, last_);
    return Reason(frame);
  }

  insert::BelowLook Look(const insert::Pixel& near, double search_px) override {
    std::this_thread::sleep_for(milliseconds(600));  // 멈춘 뒤의 장면을 본다
    insert::BelowLook out;
    std::vector<double> u, v, push;
    for (int i = 0; i < kFrames; ++i) {
      const cv::Mat frame = NextFrame(s_.frame_file, last_);
      out.blocked = Reason(frame);
      if (!out.blocked.empty()) return out;
      push.push_back(insert::RodPushPx(reference_, frame, k_));
      if (const auto hole = insert::FindHoleBelow(frame, k_, near, search_px)) {
        u.push_back(hole->u);
        v.push_back(hole->v);
      }
    }
    const auto median = [](std::vector<double> values) {
      std::sort(values.begin(), values.end());
      return values[values.size() / 2];
    };
    out.push_px = median(push);
    if (int(u.size()) > kFrames / 2) out.hole = insert::Pixel{median(u), median(v)};
    return out;
  }

 private:
  std::string Reason(const cv::Mat& frame) const {
    if (frame.empty()) return "카메라 영상이 멈췄습니다";
    if (frame.size() != reference_.size()) return "카메라 해상도가 기준과 다릅니다";
    const double changed = insert::ChangedFraction(reference_, frame, k_.clear_regions);
    if (changed > s_.clear_fraction) return "화면 가림 (감시 영역 " + std::to_string(int(changed * 100)) + "% 변화)";
    return "";
  }

  const insert::BelowSettings& s_;
  const insert::BelowSkewer& k_;
  cv::Mat reference_;
  std::filesystem::file_time_type last_{};
};

// 높이마다 측정값과 관절 토크를 CSV 로 남긴다 (반복 시험 기록, 힘 정보 확인용).
class CsvLog : public insert::IBelowLog {
 public:
  CsvLog(const std::string& path, FRRobot& robot, int skewer) : robot_(robot), skewer_(skewer) {
    if (path.empty()) return;
    const bool fresh = !std::filesystem::exists(path);
    file_.open(path, std::ios::app);
    if (!file_) throw std::runtime_error("기록 파일을 열 수 없습니다: " + path);
    if (fresh) file_ << "time,skewer,x,y,z,hole_u,hole_v,error_px,push_px,t1,t2,t3,t4,t5,t6\n";
  }
  void Add(const insert::BelowRecord& r) override {
    if (!file_.is_open()) return;
    float torque[6] = {};
    const bool read = robot_.GetJointTorques(1, torque) == 0;
    file_ << std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count()
          << ',' << skewer_ << ',' << r.x << ',' << r.y << ',' << r.z << ',';
    if (r.hole) file_ << r.hole->u << ',' << r.hole->v;
    else file_ << ',';
    file_ << ',' << r.error_px << ',' << r.push_px;
    for (float t : torque) {
      file_ << ',';
      if (read) file_ << t;
    }
    file_ << std::endl;
  }

 private:
  FRRobot& robot_;
  int skewer_;
  std::ofstream file_;
};

int Baseline(const insert::BelowSettings& s, const insert::BelowSkewer& k, bool reset) {
  std::filesystem::file_time_type last{};
  const cv::Mat frame = NextFrame(s.frame_file, last);
  if (frame.empty()) throw std::runtime_error("카메라 영상이 없습니다. webcam_view.py 창을 켜세요");
  const cv::Mat reference = cv::imread(s.reference_image);
  if (!reset && !reference.empty()) {
    const double shift = insert::TipShiftPx(reference, frame, k);
    const double changed = insert::ChangedFraction(reference, frame, k.clear_regions);
    std::cout << k.number << "번 막대 끝 이동 " << shift << " px, 감시 영역 변화 " << changed * 100 << "%\n";
    if (shift > s.camera_shift_px || changed > s.clear_fraction) {
      std::cerr << "[중단] 카메라나 막대가 움직였거나 화면에 무언가 있습니다. 확인 후 다시 재세요\n";
      return 1;
    }
  }
  std::filesystem::create_directories(std::filesystem::path(s.reference_image).parent_path());
  if (!cv::imwrite(s.reference_image, frame)) throw std::runtime_error("기준 화면을 저장하지 못했습니다");
  std::cout << "기준 화면 저장: " << s.reference_image << (reset ? " (tip 값이 맞는지 확인하세요)" : "") << "\n";
  return 0;
}

int Analyze(const insert::BelowSettings& s, const insert::BelowSkewer& k, const std::string& image, double z) {
  const cv::Mat bgr = cv::imread(image);
  if (bgr.empty()) throw std::runtime_error("사진을 읽지 못했습니다: " + image);
  const auto hole = insert::FindHoleBelow(bgr, k, s.model.AtHeight(k.tip, z), s.hole_search_px);
  if (!hole) {
    std::cout << "구멍을 찾지 못했습니다\n";
    return 1;
  }
  const insert::Pixel q = s.model.ToContact(*hole, z);
  const auto d = insert::Correction(k.jacobian, q, k.tip, 100);
  std::printf("구멍 (%.1f, %.1f) -> 접촉 때 (%.1f, %.1f), 막대 끝과 (%.1f, %.1f) px -> 이동 x %+.2f y %+.2f mm\n",
              hole->u, hole->v, q.u, q.v, q.u - k.tip.u, q.v - k.tip.v, d.x, d.y);
  return 0;
}

int Insert(const insert::BelowSettings& s, const insert::BelowSkewer& k, const fr5::CommandLine& cli) {
  FileCamera camera(s, k);  // 로봇보다 먼저 확인한다
  const std::string blocked = camera.Blocked();
  if (!blocked.empty()) throw std::runtime_error(blocked);
  insert::ConsoleOperator user;
  fr5::RobotSession session(cli.GetString("ip"));
  if (!session.Connect()) return 1;
  fr5::MotionController motion(session.robot());
  fr5::GripperOptions options;
  options.index = cli.GetInt("index");
  fr5::GripperController gripper_control(session.robot(), options);
  fr5::PoseStore poses(cli.GetString("pose-file"));
  poses.Load();
  int rc = 1;
  try {
    if (!motion.RequireExpectedTool()) session.Exit(1);
    if (cli.Flag("auto-mode") && !motion.SwitchToAutoMode()) session.Exit(1);
    insert::Fr5Arm arm(session.robot(), motion, poses);
    insert::Fr5Gripper gripper(gripper_control);
    CsvLog log(cli.GetString("log"), session.robot(), k.number);
    insert::BelowInsert(s, k, arm, gripper, camera, log, user).Run();
    rc = 0;
  } catch (const std::exception& e) {
    std::cerr << "[중단] " << e.what() << "\n";
  }
  session.Exit(rc);
}

}  // namespace

int main(int argc, char** argv) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("pose-file", "저장 자세 CSV", "FR5_POSE_FILE", "taught_poses.csv")
      .AddValue("config", "아래보기 설정 YAML", "FR5_BELOW_VIEW", "config/below_view.yaml")
      .AddValue("skewer", "꼬챙이 번호", "", "1")
      .AddValue("image", "analyze: 사진", "", "")
      .AddValue("z", "analyze: 사진을 찍은 TCP z [mm]", "", "200")
      .AddValue("log", "insert: 측정 기록 CSV (덧붙임)", "", "")
      .AddValue("index", "그리퍼 번호", "FR5_GRIPPER_INDEX", "1")
      .AddFlag("reset", "baseline: 기준 화면을 새로 저장")
      .AddFlag("auto-mode", "컨트롤러를 자동 모드로 바꾼다")
      .AddFlag("confirm-motion", "로봇을 실제로 움직인다")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  const std::string& command = cli.command();
  if (cli.Flag("help") || (command != "baseline" && command != "analyze" && command != "plan" && command != "insert")) {
    std::cout << "사용법: servo_tool baseline|analyze|plan|insert --skewer <번호>\n" << cli.Help();
    return cli.Flag("help") ? 0 : 2;
  }
  try {
    insert::BelowSkewer skewer;
    const insert::BelowSettings settings =
        insert::LoadBelowSettings(cli.GetString("config"), cli.GetInt("skewer"), skewer);
    if (command == "baseline") return Baseline(settings, skewer, cli.Flag("reset"));
    if (command == "analyze") return Analyze(settings, skewer, cli.GetString("image"), cli.GetDouble("z"));
    insert::ApplySession(settings.session_file, settings.session_max_hours, skewer);
    std::cout << skewer.number << "번: 시작 x " << skewer.start.x << " y " << skewer.start.y << ", 높이";
    for (double z : settings.levels) std::cout << ' ' << z;
    std::cout << " mm, 속도 " << settings.line_speed << "%, 그리퍼는 열지 않음\n";
    if (command == "plan") return 0;
    if (!cli.Flag("confirm-motion")) {
      std::cerr << "[안내] insert 는 로봇을 움직입니다. 주변을 확인하고 --confirm-motion 을 붙이세요.\n";
      return 2;
    }
    return Insert(settings, skewer, cli);
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    return 1;
  }
}
