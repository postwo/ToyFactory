// 아래보기 삽입의 원근 모형·보정·순서를 로봇과 카메라 없이 확인한다.
#include <cmath>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>

#include "below_view.hpp"

namespace {

int failures = 0;
void Check(bool ok, const std::string& what) {
  if (!ok) {
    std::cerr << "[실패] " << what << "\n";
    ++failures;
  }
}

using insert::Pixel;
using insert::Tcp;

struct Arm : insert::IArm {
  Tcp now;
  double lowest = 1e9;
  int moves = 0;
  Tcp Current() override { return now; }
  void Line(const Tcp& target, int) override {
    now = target;
    lowest = std::min(lowest, target.z);
    ++moves;
  }
  void Joint(const Tcp&, const std::string&, double, int) override {}
};

struct Gripper : insert::IGripper {
  void Open() override { opened = true; }
  bool Close() override { return true; }
  bool Holding() override { return holding; }
  bool holding = true, opened = false;
};

// 참값: 로봇이 (goal_x, goal_y) 에 있으면 접촉 때 구멍이 막대 끝에 온다
struct Camera : insert::IBelowCamera {
  const insert::BelowSettings& s;
  const insert::BelowSkewer& k;
  const Arm& arm;
  double goal_x, goal_y, push = 0;
  int block_after_moves = 1000;
  Camera(const insert::BelowSettings& settings, const insert::BelowSkewer& skewer, const Arm& a, double dx, double dy)
      : s(settings), k(skewer), arm(a), goal_x(skewer.start.x + dx), goal_y(skewer.start.y + dy) {}
  std::string Blocked() override { return arm.moves >= block_after_moves ? "화면 가림" : ""; }
  insert::BelowLook Look(const Pixel&, double) override {
    const double ex = arm.now.x - goal_x, ey = arm.now.y - goal_y;
    const Pixel q{k.tip.u + k.jacobian.du_dx * ex + k.jacobian.du_dy * ey,
                  k.tip.v + k.jacobian.dv_dx * ex + k.jacobian.dv_dy * ey};
    return {Blocked(), s.model.AtHeight(q, arm.now.z), push};
  }
};

struct Log : insert::IBelowLog {
  void Add(const insert::BelowRecord& r) override { last = r; }
  insert::BelowRecord last;
};

struct User : insert::IOperator {
  bool Confirm(const std::string&) override { return true; }
  void Report(const std::string&) override {}
};

bool Throws(insert::BelowInsert& task) {
  try {
    task.Run();
  } catch (const std::runtime_error&) {
    return true;
  }
  return false;
}

}  // namespace

int main(int argc, char** argv) {
  const std::string root = argc > 1 ? argv[1] : ".";
  insert::BelowSkewer k;
  const insert::BelowSettings s = insert::LoadBelowSettings(root + "/config/below_view.yaml", 2, k);

  // 원근 모형은 왕복해도 같다
  const Pixel q{1150, 60};
  const Pixel back = s.model.ToContact(s.model.AtHeight(q, 200), 200);
  Check(std::hypot(back.u - q.u, back.v - q.v) < 1e-9, "원근 모형 왕복");

  // 2026-11-29 실측: z 200 의 한 번 측정으로 구한 위치가 실제 성공 위치와 1 mm 안 (starfruit 2번, orange 1번)
  const auto predicted = [&](int number, Pixel hole, double x, double y) {
    insert::BelowSkewer skewer;
    insert::LoadBelowSettings(root + "/config/below_view.yaml", number, skewer);
    const auto d = insert::Correction(skewer.jacobian, s.model.ToContact(hole, 200.1), skewer.tip, 100);
    return cv::Point2d(x + d.x, y + d.y);
  };
  const auto star = predicted(2, {1074.6, 68.1}, -668.0, -113.5);
  Check(std::hypot(star.x + 667.0, star.y + 114.95) < 1.0, "starfruit 예측이 성공 위치와 1 mm 안");
  const auto orange = predicted(1, {247.7, 199.2}, -685.54, -270.55);
  Check(std::hypot(orange.x + 686.9, orange.y + 269.95) < 1.0, "orange 예측이 성공 위치와 1 mm 안");

  {  // 공정 시작 때 잰 위치를 적용한다. 없거나 오래되면 거절
    const std::string path = (std::filesystem::temp_directory_path() / "glr_rod_session_test.yaml").string();
    const auto write = [&](std::time_t when) {
      std::ofstream(path) << "created_unix: " << when << "\nskewers:\n  2: {delta_mm: [1.5, -2.0], tip_shift_px: [9, -12]}\n";
    };
    const auto apply = [&](insert::BelowSkewer& skewer) {
      try {
        insert::ApplySession(path, 12, skewer);
      } catch (const std::runtime_error&) {
        return false;
      }
      return true;
    };
    insert::BelowSkewer moved = k;
    write(std::time(nullptr));
    Check(apply(moved), "공정 위치 읽기");
    Check(std::fabs(moved.start.x - k.start.x - 1.5) < 1e-9 && std::fabs(moved.start.y - k.start.y + 2.0) < 1e-9 &&
              std::fabs(moved.tip.u - k.tip.u - 9) < 1e-9 && moved.rod_patch.y == k.rod_patch.y - 12,
          "옮겨진 만큼 적용");
    write(std::time(nullptr) - 13 * 3600);
    Check(!apply(moved), "오래된 값 거절");
    std::filesystem::remove(path);
    Check(!apply(moved), "값이 없으면 거절");
  }

  const Tcp above = k.start.At(k.start.x, k.start.y, 230);
  {  // 어긋남 (2, -1.5) mm 를 보정하고 마지막 높이까지 간다. 그리퍼는 열지 않는다
    Arm arm{};
    arm.now = above;
    Gripper gripper;
    Camera camera(s, k, arm, 2.0, -1.5);
    Log log;
    User user;
    insert::BelowInsert task(s, k, arm, gripper, camera, log, user);
    Check(!Throws(task), "정상 삽입");
    Check(std::hypot(arm.now.x - camera.goal_x, arm.now.y - camera.goal_y) < 0.5, "보정 결과 0.5 mm 안");
    Check(std::fabs(arm.now.z - s.levels.back()) < 1e-9 && !gripper.opened, "마지막 높이, 그리퍼 유지");
  }
  const auto stops = [&](const char* name, double dx, double push, int block_after, bool holding, Tcp from) {
    Arm arm{};
    arm.now = from;
    Gripper gripper;
    gripper.holding = holding;
    Camera camera(s, k, arm, dx, 0);
    camera.push = push;
    camera.block_after_moves = block_after;
    Log log;
    User user;
    insert::BelowInsert task(s, k, arm, gripper, camera, log, user);
    Check(Throws(task), name);
    return arm.moves;
  };
  Check(stops("처음부터 가림", 0, 0, 0, true, above) == 0, "가리면 움직이지 않는다");
  Check(stops("도중 가림", 0, 0, 2, true, above) == 2, "가린 뒤에는 더 움직이지 않는다");
  Check(stops("과일 없음", 0, 0, 1000, false, above) == 0, "과일이 없으면 움직이지 않는다");
  Check(stops("엉뚱한 시작", 0, 0, 1000, true, k.start.At(k.start.x + 100, k.start.y, 230)) == 0, "시작 위치 검사");
  Check(stops("막대 밀림", 0, 9, 1000, true, above) == 1, "밀리면 멈춘다");
  Check(stops("보정 한도", 12, 0, 1000, true, above) <= 4, "한도를 넘는 보정은 하지 않는다");

  std::cout << (failures ? "시험 실패 " + std::to_string(failures) : std::string("시험 통과")) << "\n";
  return failures ? 1 : 0;
}
