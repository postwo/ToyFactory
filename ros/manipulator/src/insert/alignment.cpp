#include "alignment.hpp"

#include <algorithm>
#include <cmath>
#include <opencv2/core.hpp>
#include <stdexcept>

namespace insert {

Alignment::Alignment(const AlignmentSettings& settings) : settings_(settings) {
  const ImageJacobian& j = settings_.jacobian;
  if (std::fabs(j.du_dy) < 0.5 || std::fabs(j.du_dx * j.dv_dy - j.du_dy * j.dv_dx) < 1.0)
    throw std::invalid_argument("화면 계수(jacobian)가 잘못됐습니다");
}

// 모델: 구멍 화면 위치 p(t) = p0 + J R(t) e.  미지수는 p0(2), e(2).
HoleOffset Alignment::SolveHoleOffset(const std::vector<RotationSample>& samples) const {
  double lo = 0, hi = 0;
  for (const auto& s : samples) {
    lo = std::min(lo, s.turn_deg);
    hi = std::max(hi, s.turn_deg);
  }
  if (samples.size() < 3 || hi - lo < 90) throw std::runtime_error("회전 측정은 90 도 이상 벌어진 3개가 필요합니다");

  const ImageJacobian& j = settings_.jacobian;
  cv::Mat a(int(samples.size()) * 2, 4, CV_64F), b(int(samples.size()) * 2, 1, CV_64F), x;
  for (size_t i = 0; i < samples.size(); ++i) {
    const double t = samples[i].turn_deg * CV_PI / 180.0, c = std::cos(t), s = std::sin(t);
    const int u = int(i) * 2, v = u + 1;
    const double row_u[4] = {1, 0, j.du_dx * c + j.du_dy * s, -j.du_dx * s + j.du_dy * c};
    const double row_v[4] = {0, 1, j.dv_dx * c + j.dv_dy * s, -j.dv_dx * s + j.dv_dy * c};
    for (int k = 0; k < 4; ++k) {
      a.at<double>(u, k) = row_u[k];
      a.at<double>(v, k) = row_v[k];
    }
    b.at<double>(u) = samples[i].hole.u;
    b.at<double>(v) = samples[i].hole.v;
  }
  if (!cv::solve(a, b, x, cv::DECOMP_SVD)) throw std::runtime_error("구멍 어긋남을 계산하지 못했습니다");
  const cv::Mat residual = a * x - b;
  HoleOffset out{x.at<double>(2), x.at<double>(3), 0};
  for (int i = 0; i < residual.rows; i += 2)
    out.max_residual_px =
        std::max(out.max_residual_px, std::hypot(residual.at<double>(i), residual.at<double>(i + 1)));
  if (out.max_residual_px > settings_.max_residual_px)
    throw std::runtime_error("회전 측정값이 서로 맞지 않습니다. 구멍 검출이나 파지를 확인하세요");
  return out;
}

std::optional<double> Alignment::HoleOffsetPx(const Observation& seen) const {
  if (!seen.hole) return std::nullopt;
  return seen.rod.XAt(seen.hole->v) - seen.hole->u;
}

bool Alignment::Aligned(double offset_px) const { return std::fabs(offset_px) <= settings_.tolerance_px; }
bool Alignment::NearContact(const Pixel& hole) const { return hole.v >= settings_.contact_row; }
bool Alignment::Deflected(double deflection_px) const {
  return std::fabs(deflection_px) > settings_.max_deflection_px;
}

double Alignment::CorrectionForOffset(double offset_px) const {
  return std::clamp(offset_px / settings_.jacobian.du_dy, -settings_.max_step_mm, settings_.max_step_mm);
}

bool Alignment::WithinTotalLimit(double dx_mm, double dy_mm) const {
  return std::hypot(dx_mm, dy_mm) <= settings_.max_total_mm;
}

}  // namespace insert
