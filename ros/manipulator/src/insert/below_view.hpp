// 아래에서 올려다보는 웹캠으로 맞추며 꼬챙이에 넣는다: 원근 모형, 화면 분석, 설정, 순서.
//
// 원근 모형: 로봇을 수직으로만 내리면 화면의 구멍은 한 점(center)으로 모이듯 움직인다.
//   p(z) = center + (q - center) * D / (D + z - contact_z)
// q 는 접촉 높이(contact_z)에서 보일 위치다. 그래서 막대에서 먼 높이에서 한 번 재면 접촉 때의 어긋남을 알 수 있다.
// 2026-11-29 삽입 4회의 기록으로 맞춘 값: 한 묶음을 빼고 예측해 평균 1.6 px (약 0.3 mm), 최대 3.6 px.
#pragma once
#include <opencv2/core.hpp>
#include <optional>
#include <string>
#include <vector>

#include "alignment.hpp"
#include "ports.hpp"

namespace insert {

struct Perspective {
  Pixel center{640, 102};
  double distance_mm = 172;  // 접촉 평면에서 카메라까지
  double contact_z = 169;    // 구멍 밑면이 막대 끝에 닿는 TCP z
  // TCP z 에서 본 위치 -> 접촉 높이에서 보일 위치, 그 반대
  Pixel ToContact(const Pixel& seen, double z) const;
  Pixel AtHeight(const Pixel& at_contact, double z) const;
};

struct BelowSkewer {
  int number = 1;
  Pixel tip;                    // 빈 막대 끝 중심 (접촉 때 구멍이 와야 할 곳)
  double end_u = 0;             // 막대 끝 가장자리
  int body_side = -1;           // 막대 몸통이 뻗는 방향: -1 왼쪽, +1 오른쪽 (그쪽 구멍 테두리는 가려진다)
  ImageJacobian jacobian;       // 접촉 높이에서 x, y 1 mm 당 화면 이동 [px]
  double axis_u = 1, axis_v = 0;  // 화면의 막대 축 (밀림은 축에 수직인 성분만 본다)
  cv::Rect rod_patch;           // 밀림을 보는 막대 몸통 조각
  Tcp start;                    // 첫 측정 위치 x, y 와 손목 방향
  std::vector<cv::Rect> clear_regions;  // 로봇이 안 나타나는 영역 (손·사람 감시)
};

struct BelowSettings {
  std::string frame_file = "/tmp/glr_webcam_latest.jpg";
  std::string reference_image;   // 빈 막대 기준 화면 (baseline 명령이나 rod_session.py 가 저장)
  std::string session_file;      // 공정 동안 쓰는 꼬챙이 위치
  double session_max_hours = 12;
  Perspective model;
  std::vector<double> levels{200, 186, 180, 176, 173, 171, 169.5};
  double correct_above_z = 175.5;  // 이 아래에서는 옆으로 움직이지 않는다 (막대가 구멍에 들어간다)
  double tolerance_px = 3.0;       // 약 0.45 mm
  double first_step_mm = 4.0;      // 첫 높이의 보정 한도
  double step_mm = 1.0;            // 그 아래의 보정 한도
  double total_mm = 6.0;           // start 에서 벗어날 수 있는 한도
  double max_push_px = 6.0;        // 약 1 mm
  double clear_fraction = 0.04;    // 감시 영역에서 이 비율 이상 달라지면 가림
  double camera_shift_px = 2.5;    // 기준 화면에서 이만큼 어긋나면 카메라·막대가 움직인 것
  double hole_search_px = 90;      // 첫 측정에서 예상 위치 둘레를 찾는 반경
  int line_speed = 5;              // [%]
};

// 파일이 없거나 값이 빠지면 std::runtime_error.
BelowSettings LoadBelowSettings(const std::string& path, int skewer, BelowSkewer& out);

// 공정 시작 때 잰 꼬챙이 위치(rod_session.py)를 적용한다: 시작 x, y 를 막대가 옮겨진 만큼, 화면의 막대 끝·가장자리·
// 감시 조각을 웹캠에서 본 만큼 옮긴다. 파일이 없거나 max_hours 보다 오래됐으면 std::runtime_error.
void ApplySession(const std::string& path, double max_hours, BelowSkewer& skewer);

// near 둘레 search_px 안의 둥근 구멍 중심. 막대가 가리는 쪽 테두리는 빼고 원을 맞춘다.
std::optional<Pixel> FindHoleBelow(const cv::Mat& bgr, const BelowSkewer& skewer, const Pixel& near, double search_px);
// 기준 화면 대비 막대 몸통의 이동 중 축에 수직인 성분 [px] (부호 없음).
double RodPushPx(const cv::Mat& reference, const cv::Mat& bgr, const BelowSkewer& skewer);
// 감시 영역에서 기준과 달라진 픽셀 비율의 최댓값 (0~1). 밝기 전체 변화는 뺀다.
double ChangedFraction(const cv::Mat& reference, const cv::Mat& bgr, const std::vector<cv::Rect>& regions);
// 빈 장면 두 장에서 막대 끝 둘레가 움직인 거리 [px].
double TipShiftPx(const cv::Mat& reference, const cv::Mat& bgr, const BelowSkewer& skewer);
// 접촉 높이에서 보일 위치의 어긋남을 없애는 x, y 이동 [mm] (limit_mm 로 자른다).
cv::Point2d Correction(const ImageJacobian& j, const Pixel& at_contact, const Pixel& tip, double limit_mm);

struct BelowLook {
  std::string blocked;          // 비어 있지 않으면 가림·영상 멈춤 등으로 움직이면 안 되는 이유
  std::optional<Pixel> hole;
  double push_px = 0;
};

class IBelowCamera {
 public:
  virtual ~IBelowCamera() = default;
  virtual BelowLook Look(const Pixel& near, double search_px) = 0;
  virtual std::string Blocked() = 0;  // 측정 없이 가림만 확인
};

struct BelowRecord {
  double x = 0, y = 0, z = 0, error_px = -1, push_px = 0;
  std::optional<Pixel> hole;
};

class IBelowLog {
 public:
  virtual ~IBelowLog() = default;
  virtual void Add(const BelowRecord& record) = 0;
};

// 과일을 잡고 꼬챙이 위(z 195 ~ 235)에 있는 상태에서 마지막 높이까지 맞추며 내려간다. 그리퍼는 열지 않는다.
// 가림, 막대 밀림, 파지 변화, 고장, 보정 한도 초과는 std::runtime_error 로 알리고 더 움직이지 않는다.
class BelowInsert {
 public:
  BelowInsert(const BelowSettings& settings, const BelowSkewer& skewer, IArm& arm, IGripper& gripper,
              IBelowCamera& camera, IBelowLog& log, IOperator& user)
      : s_(settings), k_(skewer), arm_(arm), gripper_(gripper), camera_(camera), log_(log), user_(user) {}
  void Run();

 private:
  void MoveTo(double x, double y, double z);
  BelowLook LookAt(double z);

  const BelowSettings& s_;
  const BelowSkewer& k_;
  IArm& arm_;
  IGripper& gripper_;
  IBelowCamera& camera_;
  IBelowLog& log_;
  IOperator& user_;
  double x_ = 0, y_ = 0;
  std::optional<Pixel> predicted_;  // 마지막으로 잰 구멍에서 구한 접촉 위치
};

}  // namespace insert
