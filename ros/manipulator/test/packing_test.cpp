// 손목 카메라 패킹의 판정(토크 감시, 박스 스티커 감시)·기준 파일·스티커 2개 추적을 로봇과
// 카메라 없이 확인한다.
#include <array>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <optional>
#include <string>
#include <vector>

#include "packing_logic.hpp"
#include "packing_report.hpp"
#include "packing_reference.hpp"
#ifdef PACKING_TEST_TRACKER
#include <opencv2/imgproc.hpp>

#include "packing_tracker.hpp"
#endif

namespace {

int failures = 0;
void Check(bool ok, const std::string& what) {
  if (!ok) {
    std::cerr << "[실패] " << what << "\n";
    ++failures;
  }
}

std::string State(const char* state) { return state ? state : ""; }

void TestTorqueMonitor() {
  using Torques = std::array<double, 6>;
  {
    packing::TorqueMonitor monitor({2.0, 5.0});
    Check(State(monitor.observe(Torques{1, 20, 10, 2, 0.5, 0.1})) == "TORQUE_OK", "토크: 첫 값은 시작점");
    Check(State(monitor.observe(Torques{1, 20.8, 10.5, 2, 0.5, 0.1})) == "TORQUE_OK",
          "토크: 작은 변화는 계속");
    Check(monitor.step_joint() == 2, "토크: 가장 크게 바뀐 관절 (2번)");
    Check(State(monitor.observe(Torques{1, 23.5, 10.5, 2, 0.5, 0.1})) == "STOP_TORQUE_STEP",
          "토크: 한 단계에 2.7 N·m 바뀌면 정지");
    Check(State(monitor.observe(Torques{1, 20, 10, 2, 0.5, 0.1})) == "STOP_TORQUE_STEP",
          "토크: 정지는 유지된다");
  }
  {
    // 한 단계씩은 작아도 쌓이면 멈춘다.
    packing::TorqueMonitor monitor({2.0, 5.0});
    double j3 = 10;
    std::string state;
    for (int i = 0; i < 6 && state != "STOP_TORQUE_TOTAL"; ++i) {
      state = State(monitor.observe(Torques{0, 0, j3, 0, 0, 0}));
      j3 += 1.5;
    }
    Check(state == "STOP_TORQUE_TOTAL", "토크: 누적 5 N·m 넘으면 정지");
  }
  {
    packing::TorqueMonitor monitor({2.0, 5.0});
    monitor.observe(Torques{});
    Check(State(monitor.observe(std::nullopt)) == "STOP_TORQUE_UNREAD", "토크: 못 읽으면 정지");
  }
}

// 손목 카메라가 박스로 다가가는 모습: 박스 위 점은 화면 중심에서 거리에 반비례해 벌어진다.
// 카메라가 공구축에서 기울어 있어 박스까지 거리는 하강량보다 덜 줄어든다 (cos 49°).
packing::LidPixels BoxPixels(double descended_mm, double push_px = 0) {
  constexpr double kStartMm = 320, kCos = 0.656, kCx = 640, kCy = 360;
  const double scale = kStartMm / (kStartMm - descended_mm * kCos);
  const packing::Pixel left{kCx + (-180) * scale, kCy + (90) * scale};
  const packing::Pixel right{kCx + (170) * scale, kCy + (110) * scale};
  return {{left.x + push_px, left.y}, right};
}

// box_approach → lid_seat 의 실제 내림 (264.3 → 129.5 mm): 10 mm 로 내려가다 안착 위 30 mm 부터 5 mm.
std::vector<double> DescentSteps() {
  std::vector<double> steps;
  double z = 264.3;
  const double seat = 129.5;
  while (z > seat) {
    const double step = z - seat > 40 ? 10 : 5;
    const double next = std::max(seat, z - step);
    steps.push_back(z - next);
    z = next;
  }
  return steps;
}

struct BoxRun {
  std::string state;
  double worst_skew_px = 0;
  double worst_ratio_error = 0;  // |따라옴 비율 - 1| 의 최대
};

BoxRun RunBox(std::optional<std::size_t> push_at = std::nullopt, double push_px = 0) {
  packing::FollowLimits limits{4, 0.5, 1.8, 1, 5, 0.3};
  limits.expect_from_last_step = true;
  packing::FollowMonitor monitor(limits);
  BoxRun run{State(monitor.observe(BoxPixels(0), 0))};
  double descended = 0;
  const auto steps = DescentSteps();
  for (std::size_t i = 0; i < steps.size() && run.state == "LID_HELD"; ++i) {
    descended += steps[i];
    const double push = push_at && i >= *push_at ? push_px : 0;
    run.state = State(monitor.observe(BoxPixels(descended, push), steps[i]));
    // 첫 단계는 배우기만 한다 (좌우가 반대로 벌어지는 것이 정상이라 좌우 차는 보지 않는다).
    if (i == 0) continue;
    run.worst_skew_px = std::max(run.worst_skew_px, monitor.skew_px());
    if (const auto ratio = monitor.ratio()) {
      run.worst_ratio_error = std::max(run.worst_ratio_error, std::abs(*ratio - 1));
    }
  }
  return run;
}

void TestBoxFollow() {
  const auto normal = RunBox();
  Check(normal.state == "LID_HELD", "박스 감시: 다가가며 벌어지는 박스는 끝까지 정상");
  // 지난 단계로 예상하면 원근으로 커지는 이동을 바로 따라가서 오차가 작다 (평균으로 예상하면 같은
  // 하강에서 좌우 차 1.8 px, 비율 1.38 까지 벌어진다). 그만큼 한도를 좁게 잡을 수 있다.
  Check(normal.worst_skew_px < 1.0, "박스 감시: 정상 하강의 좌우 차는 1 px 미만");
  Check(normal.worst_ratio_error < 0.1, "박스 감시: 정상 하강의 따라옴 비율은 1 ± 0.1");
  Check(RunBox(8, 8).state != "LID_HELD", "박스 감시: 박스 왼쪽이 8 px 밀리면 정지");
}

std::filesystem::path TempFile(const std::string& name) {
  return std::filesystem::temp_directory_path() / ("packing_test_" + name);
}

void TestTransferAlignment() {
  const packing::TcpPose scan{600, -600, 250, -168, 0, -90};
  const packing::TcpPose approach{430, -660, 260, 180, 1, 180};
  const auto near = [](const packing::TcpPose& a, const packing::TcpPose& b) {
    return std::abs(a.x_mm - b.x_mm) < 1e-6 && std::abs(a.y_mm - b.y_mm) < 1e-6
           && std::abs(a.z_mm - b.z_mm) < 1e-6 && std::abs(a.rx_deg - b.rx_deg) < 1e-6
           && std::abs(a.ry_deg - b.ry_deg) < 1e-6
           && std::abs(std::remainder(a.rz_deg - b.rz_deg, 360.0)) < 1e-6;
  };
  // 그대로면 approach 그대로.
  Check(near(packing::transfer_alignment(scan, scan, approach), approach), "옮김: 정렬 이동이 없으면 그대로");
  // 평행 이동은 그대로 더해진다 (높이·rx·ry 는 approach 그대로).
  auto moved = scan;
  moved.x_mm += 5;
  moved.y_mm -= 3;
  moved.z_mm += 7;
  auto expect = approach;
  expect.x_mm += 5;
  expect.y_mm -= 3;
  Check(near(packing::transfer_alignment(scan, moved, approach), expect), "옮김: XY 평행 이동");
  // 회전은 scan 자세를 중심으로 돈다: scan 에서 +x 로 170 mm 떨어진 approach 를 90° 돌리면 +y 쪽.
  const packing::TcpPose a2{770, -600, 260, 180, 0, 180};
  auto turned = scan;
  turned.rz_deg = 0;  // -90° → 0°: +90° 회전
  const auto t = packing::transfer_alignment(scan, turned, a2);
  Check(near(t, {600, -430, 260, 180, 0, -90}), "옮김: scan 중심 90° 회전");
  // ±180° 를 넘는 각도도 감싼다.
  auto small = scan;
  small.rz_deg = -91;
  Check(std::abs(packing::transfer_alignment(scan, small, approach).rz_deg - 179) < 1e-6,
        "옮김: 회전 각도 감싸기");
}

// 카메라가 비스듬히 내려다보는 수평면: z = a x + b y + c 위의 점들 (mm).
std::vector<packing::Point3> PlanePoints(double a, double b, double c, double noise_mm = 0) {
  std::vector<packing::Point3> points;
  unsigned seed = 12345;
  for (int v = -40; v <= 40; v += 4) {
    for (int u = -60; u <= 60; u += 4) {
      seed = seed * 1103515245u + 12345u;
      const double jitter = noise_mm * (((seed >> 16) % 2001) / 1000.0 - 1.0);
      points.push_back({double(u), double(v), a * u + b * v + c + jitter});
    }
  }
  return points;
}

void TestClosure() {
  const packing::DepthPlane reference{0.1, 0.9, 300};
  const auto fitted = packing::fit_depth_plane(PlanePoints(0.1, 0.9, 300, 1.0));
  Check(fitted && std::abs(fitted->a - 0.1) < 0.01 && std::abs(fitted->b - 0.9) < 0.01
            && std::abs(fitted->c - 300) < 0.5,
        "덮개: 잡음 1 mm 평면 맞추기");

  const auto same = packing::measure_closure(reference, PlanePoints(0.1, 0.9, 300, 1.0));
  Check(same && same->gap_mm < 0.5 && same->tilt_deg < 0.5, "덮개: 기준과 같으면 틈·기울기 0");

  // 카메라 쪽으로 4 mm 떠 있다: 법선 방향 4 mm = z 가 4·√(a²+b²+1) 만큼 가깝다.
  const double scale = std::sqrt(0.1 * 0.1 + 0.9 * 0.9 + 1);
  const auto raised = packing::measure_closure(reference, PlanePoints(0.1, 0.9, 300 - 4 * scale));
  Check(raised && std::abs(raised->offset_mm - 4) < 0.1 && std::abs(raised->gap_mm - 4) < 0.1,
        "덮개: 4 mm 뜨면 틈 4 mm (카메라 쪽 +)");
  const auto sunk = packing::measure_closure(reference, PlanePoints(0.1, 0.9, 300 + 7 * scale));
  Check(sunk && std::abs(sunk->offset_mm + 7) < 0.1 && std::abs(sunk->gap_mm - 7) < 0.1,
        "덮개: 뚜껑이 없어 7 mm 먼 면이 보여도 틈으로 잡힌다");

  // 기울기: b 를 바꾸면 법선이 돈다.
  const auto tilted = packing::measure_closure(reference, PlanePoints(0.1, 0.9 + 0.1, 300));
  const double expect = std::acos((0.1 * 0.1 + 0.9 * 1.0 + 1) / (scale * std::sqrt(0.01 + 1.0 + 1))) * 180 / 3.14159265358979;
  Check(tilted && std::abs(tilted->tilt_deg - expect) < 0.05, "덮개: 기울기 각도");

  // 벗어난 점(손가락·그림자) 20% 가 섞여도 평면은 그대로.
  auto mixed = PlanePoints(0.1, 0.9, 300, 0.5);
  for (std::size_t i = 0; i < mixed.size(); i += 5) mixed[i].z -= 80;
  const auto robust = packing::measure_closure(reference, mixed);
  Check(robust && robust->gap_mm < 0.5 && robust->tilt_deg < 0.5, "덮개: 벗어난 점은 거른다");

  Check(!packing::measure_closure(reference, {}), "덮개: 점이 없으면 판정 없음");
  Check(State(packing::assess_closure(3.2, 1.1)) == "KIT_READY", "덮개: 3.2 mm·1.1° 합격");
  Check(State(packing::assess_closure(6.0, 1.0)) == "RETRY_CLOSURE", "덮개: 틈 6 mm 다시");
  Check(State(packing::assess_closure(1.0, 3.9)) == "KIT_READY", "덮개: 기울기 3.9° 합격 (기준 4°)");
  Check(State(packing::assess_closure(1.0, 4.1)) == "RETRY_CLOSURE", "덮개: 기울기 4.1° 다시");
  Check(State(packing::assess_closure(6.0, 1.0, true)) == "PACK_FAILED", "덮개: 다시 덮어도 실패");
  Check(State(packing::assess_closure(std::nullopt, 1.0)) == "HOLD_CLOSURE_CHECK", "덮개: 못 재면 보류");
}

void TestProgressReport() {
  const auto lid = packing::align_start_report(true);
  Check(std::string(lid.phase) == "PICK" && lid.state == "MOVING_TO_LID", "보고: 뚜껑 정렬 시작");
  const auto box = packing::align_start_report(false);
  Check(std::string(box.phase) == "CARRY" && box.state == "MOVING_TO_BOX", "보고: 박스로 이동");
  Check(packing::gripped_report(2).has_value(), "보고: 잡았을 때");
  Check(!packing::gripped_report(0) && !packing::gripped_report(1) && !packing::gripped_report(3),
        "보고: 못 잡으면 없음");
}

void TestReferenceFile() {
  packing::Reference pair;
  pair.count = 2;
  pair.stickers[0] = {100.5, 200.25, {5, 200, 180}, 400};
  pair.stickers[1] = {400, 210, {6, 190, 170}, 380};
  pair.pose = {250.25, 205.1, 1.9};
  pair.spans = {299.7, 0};
  pair.tcp = packing::TcpPose{433.2, -661.5, 264.3, 179.9, 1.05, 179.96};
  const auto path = TempFile("pair.json");
  Check(packing::save_reference(path.string(), pair), "기준 파일: 2개 저장");
  const auto loaded = packing::load_reference(path.string());
  Check(loaded && loaded->count == 2, "기준 파일: 2개로 다시 읽힌다");
  if (loaded) {
    Check(std::abs(loaded->stickers[1].x_px - 400) < 1e-9 && loaded->stickers[1].hsv[0] == 6,
          "기준 파일: 두 번째 스티커 값");
    Check(std::abs(loaded->spans[0] - 299.7) < 1e-9, "기준 파일: 간격");
    Check(loaded->tcp && std::abs(loaded->tcp->z_mm - 264.3) < 1e-9, "기준 파일: TCP");
  }

  // count 가 없는 예전 파일은 4개다.
  const auto legacy = TempFile("legacy.json");
  {
    std::ofstream out(legacy);
    out << R"({"stickers": [
      {"name": "box_left", "x_px": 1, "y_px": 2, "hsv": [10, 100, 100], "area_px": 50},
      {"name": "box_right", "x_px": 3, "y_px": 4, "hsv": [10, 100, 100], "area_px": 50},
      {"name": "lid_left", "x_px": 5, "y_px": 6, "hsv": [100, 100, 100], "area_px": 50},
      {"name": "lid_right", "x_px": 7, "y_px": 8, "hsv": [100, 100, 100], "area_px": 50}],
      "pose": {"dx_px": 1, "dy_px": 2, "angle_deg": 3}, "spans_px": [10, 20]})";
  }
  const auto old = packing::load_reference(legacy.string());
  Check(old && old->count == 4 && std::abs(old->spans[1] - 20) < 1e-9, "기준 파일: 예전 4개 파일");

  const auto bad = TempFile("bad.json");
  {
    std::ofstream out(bad);
    out << R"({"count": 3, "stickers": []})";
  }
  Check(!packing::load_reference(bad.string()), "기준 파일: 2·4 가 아닌 개수는 거부");
  std::filesystem::remove(path);
  std::filesystem::remove(legacy);
  std::filesystem::remove(bad);
}

#ifdef PACKING_TEST_TRACKER
cv::Mat Scene(cv::Point2d left, cv::Point2d right) {
  cv::Mat bgr(720, 1280, CV_8UC3, cv::Scalar(120, 120, 120));
  cv::circle(bgr, left, 14, cv::Scalar(30, 30, 220), cv::FILLED);
  cv::circle(bgr, right, 14, cv::Scalar(30, 30, 220), cv::FILLED);
  cv::Mat hsv;
  cv::cvtColor(bgr, hsv, cv::COLOR_BGR2HSV);
  return hsv;
}

void TestPairTracker() {
  packing::StickerTracker tracker(30, 2);
  const cv::Point2d left(400, 300), right(800, 320);
  auto hsv = Scene(left, right);
  Check(tracker.add(hsv, 400, 300) && tracker.add(hsv, 800, 320), "추적: 2개 클릭");
  Check(!tracker.add(hsv, 600, 300), "추적: 세 번째 클릭은 무시");
  auto result = tracker.track(hsv);
  Check(result.pose.has_value(), "추적: 2개가 보이면 자세가 나온다");
  if (!result.pose) return;
  Check(tracker.capture(*result.pose, std::nullopt), "추적: 기준 저장");
  Check(tracker.reference() && tracker.reference()->count == 2, "추적: 기준은 2개");

  // 10 px 오른쪽, 5 px 아래로 옮긴다.
  hsv = Scene(left + cv::Point2d(10, 5), right + cv::Point2d(10, 5));
  result = tracker.track(hsv);
  const auto error = tracker.alignment_error(result.pose);
  Check(error && std::abs((*error)[0] - 10) < 0.5 && std::abs((*error)[1] - 5) < 0.5
            && std::abs((*error)[2]) < 0.2,
        "추적: 옮긴 만큼 정렬 오차 (10, 5 px, 0°)");

  // 한쪽이 안 보이면 자세가 없다.
  cv::Mat one(720, 1280, CV_8UC3, cv::Scalar(120, 120, 120));
  cv::circle(one, left, 14, cv::Scalar(30, 30, 220), cv::FILLED);
  cv::cvtColor(one, hsv, cv::COLOR_BGR2HSV);
  Check(!tracker.track(hsv).pose, "추적: 하나를 놓치면 자세 없음");
  Check(!tracker.lid_travel_px(result), "추적: 2개 모드에는 뚜껑 이동이 없다");
}
#endif

}  // namespace

int main() {
  TestTorqueMonitor();
  TestBoxFollow();
  TestReferenceFile();
  TestTransferAlignment();
  TestClosure();
  TestProgressReport();
#ifdef PACKING_TEST_TRACKER
  TestPairTracker();
#endif
  if (failures) {
    std::cerr << failures << "개 실패\n";
    return 1;
  }
  std::cout << "packing_test 통과\n";
  return 0;
}
