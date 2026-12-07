// 삽입 판단·영상·순서 시험 (로봇·카메라 없이, 가짜 창구와 합성 그림).
#include <cmath>
#include <iostream>
#include <opencv2/imgproc.hpp>
#include <stdexcept>

#include "insert_task.hpp"

namespace {

int failures = 0;
void Expect(bool ok, const char* what) {
  if (!ok) {
    std::cerr << "FAIL: " << what << "\n";
    ++failures;
  }
}

using insert::Tcp;
constexpr double kRodX = -689.67, kRodY = -274.4, kRz = 88.8;

insert::Recipe MakeRecipe() {
  insert::Recipe r;
  r.skewer.rod_x = kRodX;
  r.skewer.rod_y = kRodY;
  r.skewer.orientation = {0, 0, 0, -175, -1, kRz};
  r.fruit.name = "blueberry";
  r.fruit.grasp = {-477, -585, 80, -178, 3, -176};
  r.fruit.travel_z = 230;
  r.fruit.hole_hint = {940, 344};
  r.fruit.insert_steps = {188, 182, 176, 171, 167};
  return r;
}

// 구멍이 손목 축에서 (ex, ey) 벗어난 과일. 화면 위치는 jacobian 모델을 따른다.
struct FakeWorld : insert::IArm, insert::IGripper, insert::ICamera, insert::IOperator {
  Tcp tcp{-477, -585, 230, 180, 0, 90};
  double ex = -3.0, ey = 1.6;
  double rod_y_error = 0;  // 가르친 rod_y 가 실제와 다른 양
  bool holding = false, can_grip = true, answer = true, hole_visible = true, pressed = false;
  int fault_below = 0, opens = 0;
  insert::ImageJacobian j;

  void CheckMove(const Tcp& t) {
    if (std::hypot(t.x - tcp.x, t.y - tcp.y) > 0.01 && std::fabs(t.x - kRodX) < 30)
      Expect(t.z >= 176 && tcp.z >= 176, "막대 둘레의 옆 이동은 176 이상에서만");
    if (fault_below && std::fabs(t.x - kRodX) < 30 && t.z < fault_below) throw std::runtime_error("컨트롤러 고장");
  }
  Tcp Current() override { return tcp; }
  void Line(const Tcp& t, int) override {
    CheckMove(t);
    tcp = t;
  }
  void Joint(const Tcp& t, const std::string&, double min_z, int) override {
    Expect(t.z >= min_z, "관절 이동 목표가 최저 높이 위");
    tcp = t;
  }
  void Open() override {
    holding = false;
    ++opens;
  }
  bool Close() override { return holding = can_grip; }
  bool Holding() override { return holding; }
  void MarkReference() override {}
  insert::Observation Observe(const std::optional<insert::Pixel>& near) override {
    insert::Observation seen{{0.0, 960.0}, std::nullopt, pressed && tcp.z < 180 ? 8.0 : 0.0};
    if (!near || !hole_visible) return seen;
    const double t = (tcp.rz - kRz) * M_PI / 180.0;
    const double hx = tcp.x + std::cos(t) * ex - std::sin(t) * ey - kRodX;
    const double hy = tcp.y + std::sin(t) * ex + std::cos(t) * ey - (kRodY + rod_y_error);
    const double drop = 195 - tcp.z;
    seen.hole = insert::Pixel{960 + j.du_dx * hx + j.du_dy * hy, 345 + 4.1 * drop + j.dv_dx * hx + j.dv_dy * hy};
    return seen;
  }
  bool Confirm(const std::string&) override { return answer; }
  void Report(const std::string&) override {}
};

template <typename F>
bool Throws(F f) {
  try {
    f();
  } catch (const std::runtime_error&) {
    return true;
  }
  return false;
}

void TestOffsetSolver() {
  const insert::Alignment a{insert::AlignmentSettings{}};
  FakeWorld w;
  w.holding = true;
  std::vector<insert::RotationSample> samples;
  for (double turn : {0.0, 90.0, -90.0}) {
    w.tcp = {kRodX, kRodY, 195, -175, -1, kRz + turn};
    samples.push_back({turn, *w.Observe(insert::Pixel{}).hole});
  }
  const auto e = a.SolveHoleOffset(samples);
  Expect(std::fabs(e.x + 3.0) < 0.01 && std::fabs(e.y - 1.6) < 0.01, "구멍 어긋남을 되찾음");
  samples[1].hole.u += 20;
  samples.push_back(samples[0]);
  Expect(Throws([&] { a.SolveHoleOffset(samples); }), "서로 안 맞는 측정은 거부");
  Expect(Throws([&] { a.SolveHoleOffset({samples[0], samples[0], samples[0]}); }), "회전 없는 측정은 거부");
}

void TestSequence() {
  const insert::Recipe recipe = MakeRecipe();
  {
    FakeWorld w;
    w.rod_y_error = 1.0;
    insert::InsertTask task(recipe, w, w, w, w);
    task.Run();
    const Tcp t = task.target();
    Expect(std::fabs(t.x + w.ex - kRodX) < 0.1, "x 가 구멍 어긋남만큼 보정됨");
    Expect(std::fabs(t.y + w.ey - (kRodY + 1.0)) < 0.5, "y 가 내려가며 0.5 mm 안으로 보정됨");
    Expect(w.opens == 2 && !w.holding && std::fabs(w.tcp.z - 230) < 0.01, "놓고 이동 높이로 끝남");
  }
  auto stops = [&](FakeWorld& w) { return Throws([&] { insert::InsertTask(recipe, w, w, w, w).Run(); }); };
  {
    FakeWorld w;
    w.can_grip = false;
    Expect(stops(w) && std::fabs(w.tcp.z - 80) < 0.01, "못 잡으면 그 자리에서 멈춤");
  }
  {
    FakeWorld w;
    w.answer = false;
    Expect(stops(w) && std::fabs(w.tcp.z - 150) < 0.01, "확인을 거절하면 집기 전에 멈춤");
  }
  {
    FakeWorld w;
    w.ex = -12;  // 한도(6 mm)를 넘는 어긋남
    Expect(stops(w) && w.tcp.z >= 195, "보정 한도를 넘으면 닿지 않는 높이에서 멈춤");
  }
  {
    FakeWorld w;
    w.hole_visible = false;
    Expect(stops(w) && w.tcp.z >= 195, "구멍이 안 보이면 내려가지 않음");
  }
  {
    FakeWorld w;
    w.pressed = true;
    Expect(stops(w) && w.tcp.z > 170 && w.holding, "막대가 눌리면 그 높이에서 잡은 채 멈춤");
  }
  {
    FakeWorld w;
    w.fault_below = 180;
    Expect(stops(w) && w.tcp.z >= 180 && w.holding, "고장이 나면 더 내려가지 않음");
  }
  {
    FakeWorld w;
    w.tcp.z = 90;
    Expect(stops(w) && w.opens == 0, "낮은 곳에서는 시작 안 함");
  }
}

void TestDetector() {
  cv::Mat img(720, 1280, CV_8UC3, cv::Scalar(200, 200, 200));
  cv::circle(img, {945, 330}, 70, cv::Scalar(220, 190, 160), cv::FILLED);
  cv::ellipse(img, {948, 345}, {20, 12}, 0, 0, 360, cv::Scalar(40, 30, 30), cv::FILLED);
  const std::vector<cv::Point> rod{{942, 462}, {988, 462}, {1030, 719}, {984, 719}};
  const std::vector<cv::Point> other{{140, 462}, {186, 462}, {148, 719}, {102, 719}};
  cv::fillConvexPoly(img, rod, cv::Scalar(90, 150, 200));
  cv::fillConvexPoly(img, other, cv::Scalar(90, 150, 200));
  const insert::RodHoleDetector detector{insert::DetectorSettings{}};
  const auto line = detector.FindRod(img);
  Expect(line && std::fabs(line->XAt(600) - 987.5) < 3.0, "막대 중심선");
  const auto hole = detector.FindHole(img, {940, 340});
  Expect(hole && std::fabs(hole->u - 948) < 2.0 && std::fabs(hole->v - 345) < 2.0, "구멍 중심");
  Expect(!detector.FindHole(img, {700, 200}), "어두운 것이 없으면 못 찾음");

  auto shifted = [&](int dx) {
    cv::Mat out;
    const cv::Mat move = (cv::Mat_<double>(2, 3) << 1, 0, dx, 0, 1, 0);
    cv::warpAffine(img, out, move, img.size(), cv::INTER_NEAREST,
                   cv::BORDER_REPLICATE);
    return out;
  };
  Expect(std::fabs(detector.Deflection(img, shifted(4))) < 0.5, "화면 전체가 밀린 것은 눌림이 아님");
  cv::Mat bent = img.clone();
  shifted(6)(cv::Rect(880, 450, 220, 270)).copyTo(bent(cv::Rect(880, 450, 220, 270)));
  Expect(std::fabs(detector.Deflection(img, bent) - 6.0) < 0.5, "꽂는 막대만 움직인 양");
}

void TestRecipeFile(const std::string& root) {
  for (const char* fruit : {"blueberry", "kiwi", "dragonfruit"}) {
    const auto r = insert::LoadRecipe(root + "/config/insert_recipes.yaml", root + "/taught_poses.csv", fruit, 1);
    Expect(insert::InsertTask::Describe(r).size() == 5, "설정 읽기와 계획");
  }
  Expect(Throws([&] {
           insert::LoadRecipe(root + "/config/insert_recipes.yaml", root + "/taught_poses.csv", "lemon", 1);
         }),
         "없는 과일은 거부");
}

}  // namespace

int main(int argc, char** argv) {
  TestOffsetSolver();
  TestSequence();
  TestDetector();
  if (argc > 1) TestRecipeFile(argv[1]);
  std::cout << (failures == 0 ? "모든 시험 통과" : "실패 있음") << "\n";
  return failures == 0 ? 0 : 1;
}
