// 삽입 정렬 판단 (계산만). 카메라도 로봇 SDK 도 필요 없다.
//
// 고정 카메라 1대로는 앞뒤 어긋남이 안 보인다. 그래서
//   1) 손목을 돌려 구멍이 그리는 궤적에서 '구멍이 손목 축에서 벗어난 양' e 를 구해 x 를 보정하고,
//   2) 내려가면서 '구멍과 막대 중심선 연장'의 가로 차이로 y 를 미세 조정한다.
#pragma once
#include <optional>
#include <vector>

namespace insert {

struct Pixel {
  double u = 0, v = 0;
};

struct RodLine {  // 화면의 막대 중심선: u = slope * v + offset
  double slope = 0, offset = 0;
  double XAt(double v) const { return slope * v + offset; }
};

struct Observation {
  RodLine rod;
  std::optional<Pixel> hole;
  double deflection_px = 0;  // 기준 장면 대비 막대의 가로 이동 (손대지 않는 막대의 이동을 뺀 값)
};

// 로봇이 x, y 로 1 mm 움직일 때 화면 구멍이 움직이는 픽셀
struct ImageJacobian {
  double du_dx = -1.83, du_dy = -4.56, dv_dx = 2.29, dv_dy = -0.26;
};

struct RotationSample {
  double turn_deg = 0;  // 삽입 방향에서 더 돌린 각도 (작업 좌표계 z)
  Pixel hole;
};

struct HoleOffset {  // 삽입 방향일 때 손목 축에서 구멍까지 [mm]
  double x = 0, y = 0;
  double max_residual_px = 0;
};

struct AlignmentSettings {
  ImageJacobian jacobian;
  double tolerance_px = 2.0;     // 이보다 작으면 y 를 더 맞추지 않는다 (약 0.4 mm)
  double contact_row = 438;      // 구멍이 이 행보다 아래면 막대 끝에 가까워 옆으로 움직이지 않는다
  double max_deflection_px = 4.5;  // 약 1 mm. 사용자가 허용한 오차 (2026-11-29)
  double max_step_mm = 2.0;      // 한 번에 옮기는 y 보정 한도
  double max_total_mm = 6.0;     // 기준 x, y 에서 벗어날 수 있는 한도
  double max_residual_px = 3.0;  // 회전 측정이 원 모양에서 이만큼 벗어나면 믿지 않는다
};

class Alignment {
 public:
  explicit Alignment(const AlignmentSettings& settings);

  // 서로 다른 회전각 3개 이상에서 잰 구멍 위치로 e 를 최소제곱으로 구한다. 못 믿으면 std::runtime_error.
  HoleOffset SolveHoleOffset(const std::vector<RotationSample>& samples) const;

  // 구멍 높이에서 막대선 x - 구멍 x [px]. 구멍이 없으면 값이 없다.
  std::optional<double> HoleOffsetPx(const Observation& seen) const;
  bool Aligned(double offset_px) const;
  bool NearContact(const Pixel& hole) const;
  bool Deflected(double deflection_px) const;
  // 구멍을 offset_px 만큼 옮기는 y 보정 [mm] (한 번 한도로 자른다).
  double CorrectionForOffset(double offset_px) const;
  bool WithinTotalLimit(double dx_mm, double dy_mm) const;
  const AlignmentSettings& settings() const { return settings_; }

 private:
  AlignmentSettings settings_;
};

}  // namespace insert
