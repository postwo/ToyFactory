#include "insert_task.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <stdexcept>

namespace insert {
namespace {

constexpr double kNearMm = 3.0;
constexpr int kAdjustTries = 3;

template <typename... Args>
std::string Format(const char* format, Args... args) {
  char text[200];
  std::snprintf(text, sizeof(text), format, args...);
  return text;
}

}  // namespace

InsertTask::InsertTask(const Recipe& recipe, IArm& arm, IGripper& gripper, ICamera& camera, IOperator& user)
    : recipe_(recipe), arm_(arm), gripper_(gripper), camera_(camera), user_(user), alignment_(recipe.alignment),
      x_(recipe.skewer.rod_x), y_(recipe.skewer.rod_y), z_(recipe.heights.align), hint_(recipe.fruit.hole_hint) {}

std::vector<std::string> InsertTask::Describe(const Recipe& r) {
  const Tcp& g = r.fruit.grasp;
  std::string steps;
  for (double z : r.fruit.insert_steps) steps += Format(" %.0f", z);
  return {
      Format("[Pick]    %s 위 (%.1f, %.1f) z %.0f -> %.0f -> 확인 -> %.1f 에서 닫기 -> %.0f", r.fruit.name.c_str(), g.x,
             g.y, r.fruit.travel_z, r.heights.hover, g.z, r.fruit.travel_z),
      Format("[Carry]   %d번 꼬챙이 위 (%.1f, %.1f) z %.0f -> %.0f", r.skewer.number, r.skewer.rod_x, r.skewer.rod_y,
             r.heights.travel, r.heights.align),
      Format("[Measure] 손목을 +%.0f, -%.0f 도 한 번씩 돌려 구멍 어긋남 측정 -> x 보정", r.skewer.rotate_deg,
             r.skewer.rotate_deg),
      "[Insert]  z" + steps + " 로 내려가며 y 미세 조정, 막대 눌림 감시",
      Format("[Release] 확인 -> 그리퍼 열기 -> z %.0f 로 수직 상승", r.heights.travel),
  };
}

void InsertTask::Run() {
  Pick();
  Carry();
  MeasureOffset();
  Insert();
  Release();
}

void InsertTask::Ask(const std::string& question) {
  if (!user_.Confirm(question)) throw std::runtime_error("사용자가 중단했습니다");
}

void InsertTask::RequireHolding(const std::string& when) {
  if (!gripper_.Holding()) throw std::runtime_error(when + ": 과일을 잡고 있지 않습니다");
}

void InsertTask::RequireNear(const Tcp& expected, const std::string& when) {
  const Tcp now = arm_.Current();
  if (std::hypot(now.x - expected.x, std::hypot(now.y - expected.y, now.z - expected.z)) > kNearMm)
    throw std::runtime_error(when + ": 예상 위치가 아닙니다. 움직이지 않습니다");
}

Observation InsertTask::Look(bool want_hole) {
  const Observation seen = camera_.Observe(want_hole ? std::optional<Pixel>(hint_) : std::nullopt);
  if (seen.hole) hint_ = *seen.hole;
  return seen;
}

// 기준 x, y 에서 너무 벗어나면 막대나 화면 계수가 바뀐 것이므로 멈춘다.
void InsertTask::MoveTo(double x, double y, double z) {
  if (!alignment_.WithinTotalLimit(x - recipe_.skewer.rod_x, y - recipe_.skewer.rod_y))
    throw std::runtime_error(Format("보정이 한도를 넘습니다 (x %.2f, y %.2f mm)", x - recipe_.skewer.rod_x,
                                    y - recipe_.skewer.rod_y));
  x_ = x;
  y_ = y;
  z_ = z;
  arm_.Line(target(), recipe_.speeds.insert);
}

void InsertTask::Pick() {
  const FruitRecipe& f = recipe_.fruit;
  // 낮은 곳에서 옆으로 가면 부딪히므로, 이미 이동 높이에 있을 때만 시작한다
  if (arm_.Current().z < f.travel_z - 25.0)
    throw std::runtime_error(Format("시작 높이가 낮습니다. z %.0f 근처로 올린 뒤 실행하세요", f.travel_z));
  gripper_.Open();
  const Tcp above = f.grasp.AtZ(f.travel_z);
  arm_.Joint(above, f.reference_pose, f.travel_z - 25.0, recipe_.speeds.joint);
  arm_.Line(f.grasp.AtZ(recipe_.heights.hover), recipe_.speeds.line);
  Ask("손가락이 과일 위에 맞게 있습니까? 내려가서 집습니다");
  arm_.Line(f.grasp.AtZ(recipe_.heights.lift_check), recipe_.speeds.line);
  arm_.Line(f.grasp, recipe_.speeds.insert);
  if (!gripper_.Close()) throw std::runtime_error("집기 실패: 물체를 잡지 못했습니다");
  arm_.Line(f.grasp.AtZ(recipe_.heights.lift_check), recipe_.speeds.insert);
  RequireHolding("들어 올린 직후");
  arm_.Line(f.grasp.AtZ(recipe_.heights.hover), recipe_.speeds.line);
  arm_.Line(above, recipe_.speeds.line);
  RequireHolding("이동 높이");
}

void InsertTask::Carry() {
  RequireHolding("옮기기 전");
  x_ = recipe_.skewer.rod_x;
  y_ = recipe_.skewer.rod_y;
  const Tcp above = target().AtZ(recipe_.heights.travel);
  arm_.Joint(above, recipe_.skewer.reference_pose,
             std::min(recipe_.fruit.travel_z, recipe_.heights.travel) - 5.0, recipe_.speeds.joint);
  RequireNear(above, "꼬챙이 위 도착");
  MoveTo(x_, y_, recipe_.heights.align);
  RequireHolding("정렬 높이");
}

void InsertTask::MeasureOffset() {
  RequireNear(target().AtZ(recipe_.heights.align), "측정 전");
  camera_.MarkReference();  // 아직 막대에 닿지 않았다
  const Tcp base = target();
  const Pixel hint = recipe_.fruit.hole_hint;
  std::vector<RotationSample> samples;
  for (double turn : {0.0, recipe_.skewer.rotate_deg, -recipe_.skewer.rotate_deg, 0.0}) {
    arm_.Line(base.Turned(turn), recipe_.speeds.turn);
    RequireHolding("회전 중");
    hint_ = hint;
    const Observation seen = Look(true);
    if (!seen.hole) throw std::runtime_error("밑구멍을 찾지 못했습니다. 카메라 화면과 hole_hint 를 확인하세요");
    samples.push_back({turn, *seen.hole});
  }
  const HoleOffset e = alignment_.SolveHoleOffset(samples);
  user_.Report(Format("구멍 어긋남 x %+.2f, y %+.2f mm (측정 오차 %.1f px)", e.x, e.y, e.max_residual_px));
  hint_ = samples.back().hole;
  // x 는 계산값으로 옮기고, y 는 내려가며 화면으로 직접 맞춘다
  const double new_x = recipe_.skewer.rod_x - e.x;
  hint_.u += recipe_.alignment.jacobian.du_dx * (new_x - x_);
  hint_.v += recipe_.alignment.jacobian.dv_dx * (new_x - x_);
  MoveTo(new_x, y_, recipe_.heights.align);
}

void InsertTask::Insert() {
  RequireNear(target(), "삽입 전");
  std::vector<double> heights{recipe_.heights.align};
  heights.insert(heights.end(), recipe_.fruit.insert_steps.begin(), recipe_.fruit.insert_steps.end());
  bool engaged = false;  // 막대 끝에 가까워진 뒤에는 옆으로 움직이지 않는다
  for (double z : heights) {
    // 구멍은 내려간 만큼 화면 아래로 간다 (1 mm 에 약 4.5 px)
    hint_.v += (z_ - z) * 4.5;
    hint_.u += (z_ - z) * 0.8;
    MoveTo(x_, y_, z);
    Observation seen = Look(true);
    for (int i = 0; i < kAdjustTries && !engaged; ++i) {
      const auto offset = alignment_.HoleOffsetPx(seen);
      if (!offset) throw std::runtime_error("닿기 전인데 구멍이 안 보입니다. 내려가지 않습니다");
      if (alignment_.Aligned(*offset) || alignment_.NearContact(*seen.hole)) break;
      const double dy = alignment_.CorrectionForOffset(*offset);
      hint_.u += recipe_.alignment.jacobian.du_dy * dy;
      hint_.v += recipe_.alignment.jacobian.dv_dy * dy;
      MoveTo(x_, y_ + dy, z);
      seen = Look(true);
    }
    if (seen.hole && alignment_.NearContact(*seen.hole)) engaged = true;
    const auto offset = alignment_.HoleOffsetPx(seen);
    user_.Report(Format("z %.0f y %.2f: 어긋남 %+.1f px, 막대 %+.1f px", z, y_, offset ? *offset : 0.0,
                        seen.deflection_px));
    RequireHolding("하강 중");
    if (alignment_.Deflected(seen.deflection_px))
      throw std::runtime_error("막대가 눌렸습니다. 이 높이에서 멈춥니다");
  }
}

void InsertTask::Release() {
  const Tcp inserted = target();
  RequireNear(inserted.AtZ(recipe_.fruit.insert_steps.back()), "놓기 전");
  Ask("구멍이 막대에 끼워졌습니까? 그리퍼를 열고 올라옵니다");
  gripper_.Open();
  arm_.Line(inserted.AtZ(recipe_.heights.travel), recipe_.speeds.line);
}

}  // namespace insert
