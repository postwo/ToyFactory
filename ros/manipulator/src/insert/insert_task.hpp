// 과일 하나를 집어 꼬챙이에 넣는 순서: Pick -> Carry -> MeasureOffset -> Insert -> Release.
//
// 옆 이동은 막대에 닿지 않는 높이에서만, 하강·상승은 수직으로 한다. 실패하면 std::runtime_error 를 던지고 멈춘다.
#pragma once
#include <string>
#include <vector>

#include "alignment.hpp"
#include "ports.hpp"
#include "recipe.hpp"

namespace insert {

class InsertTask {
 public:
  InsertTask(const Recipe& recipe, IArm& arm, IGripper& gripper, ICamera& camera, IOperator& user);

  void Run();
  void Pick();           // 과일 위로 가서 집고 이동 높이까지 올라온다
  void Carry();          // 꼬챙이 위, 정렬 높이로 옮긴다
  void MeasureOffset();  // 손목을 한 번씩 돌려 구멍의 어긋남을 구하고 x 를 옮긴다
  void Insert();         // 내려가며 y 를 미세 조정하고 막대가 눌리는지 본다
  void Release();        // 확인 후 열고 수직으로 올라온다

  // 사람이 읽는 계획. 로봇 없이 부를 수 있다.
  static std::vector<std::string> Describe(const Recipe& recipe);

  Tcp target() const { return recipe_.skewer.orientation.At(x_, y_, z_); }

 private:
  Observation Look(bool want_hole);
  void RequireHolding(const std::string& when);
  void RequireNear(const Tcp& expected, const std::string& when);
  void Ask(const std::string& question);
  void MoveTo(double x, double y, double z);

  const Recipe& recipe_;
  IArm& arm_;
  IGripper& gripper_;
  ICamera& camera_;
  IOperator& user_;
  Alignment alignment_;
  double x_, y_, z_;
  Pixel hint_;  // 다음에 구멍을 찾을 화면 위치
};

}  // namespace insert
