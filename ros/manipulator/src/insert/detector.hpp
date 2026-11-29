// 고정 카메라 화면에서 막대 중심선, 과일 밑구멍, 막대 이동량을 찾는다 (OpenCV). 로봇과 통신하지 않는다.
#pragma once
#include <opencv2/core.hpp>
#include <optional>

#include "alignment.hpp"

namespace insert {

struct DetectorSettings {
  cv::Rect rod_roi{900, 520, 160, 196};       // 꽂는 막대만 보이는 영역 (1280x720)
  cv::Rect still_roi{100, 560, 90, 100};      // 손대지 않는 다른 막대 (카메라 화면 흔들림 확인용)
  cv::Rect watch_roi{945, 560, 90, 100};      // 꽂는 막대의 이동량을 보는 조각
  int hole_window_x = 40, hole_window_y = 24;  // 예상 위치 둘레에서 구멍을 찾는 창의 절반 크기
  double hole_max_distance = 30;              // 예상 위치에서 이보다 멀면 구멍이 아니라고 본다
};

class RodHoleDetector {
 public:
  explicit RodHoleDetector(const DetectorSettings& settings) : settings_(settings) {}

  std::optional<RodLine> FindRod(const cv::Mat& bgr) const;
  // 과일 색과 상관없이, 예상 위치 둘레의 가장 큰 어두운 덩어리를 구멍으로 본다.
  std::optional<Pixel> FindHole(const cv::Mat& bgr, const Pixel& near) const;
  // 기준 장면 대비 (꽂는 막대 이동 - 손대지 않는 막대 이동) [px]. 정규화 상관이라 밝기 변화에 둔감하다.
  double Deflection(const cv::Mat& reference_bgr, const cv::Mat& bgr) const;

 private:
  double Shift(const cv::Mat& reference, const cv::Mat& current, const cv::Rect& roi) const;
  DetectorSettings settings_;
};

}  // namespace insert
