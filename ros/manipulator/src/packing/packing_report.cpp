#include "packing_report.hpp"

#include <cmath>
#include <iomanip>
#include <locale>
#include <sstream>

namespace packing {
namespace {

// 큰따옴표와 역슬래시만 피하면 된다. 상태 이름은 ASCII 라 그 밖의 이스케이프는 쓰지 않는다.
void WriteString(std::ostringstream& out, const std::string& text) {
  out << '"';
  for (char c : text) {
    if (c == '"' || c == '\\') out << '\\';
    out << c;
  }
  out << '"';
}

void WriteNumber(std::ostringstream& out, const char* key, const std::optional<double>& value) {
  out << ",\"" << key << "\":";
  if (value && std::isfinite(*value)) {
    // 고정 소수점으로 쓴다. 기본 서식은 큰 값에서 1e+06 처럼 나와 JSON 으로는 읽히지만
    // 자릿수가 들쭉날쭉해 로그로 견주기 어렵다.
    out << std::fixed << std::setprecision(3) << *value;
  } else {
    out << "null";
  }
}

}  // namespace

std::string to_json(const Report& report) {
  std::ostringstream out;
  out.imbue(std::locale::classic());   // 소수점이 쉼표인 로캘에서도 JSON 이 깨지지 않게
  out << "{\"phase\":";
  WriteString(out, report.phase ? report.phase : "");
  out << ",\"state\":";
  WriteString(out, report.state);
  out << ",\"stopped\":" << (report.stopped ? "true" : "false");
  WriteNumber(out, "gap_mm", report.gap_mm);
  WriteNumber(out, "tilt_deg", report.tilt_deg);
  WriteNumber(out, "descended_mm", report.descended_mm);
  WriteNumber(out, "travel_px", report.travel_px);
  WriteNumber(out, "skew_px", report.skew_px);
  WriteNumber(out, "follow_ratio", report.follow_ratio);
  out << '}';
  return out.str();
}

Report align_start_report(bool lid_target) {
  Report out;
  out.phase = lid_target ? "PICK" : "CARRY";
  out.state = lid_target ? "MOVING_TO_LID" : "MOVING_TO_BOX";
  return out;
}

std::optional<Report> gripped_report(int gripper_state) {
  // 1 목표 도달(빈손으로 닫힘), 3 놓침, 0 시간 초과는 잡은 것이 아니다.
  if (gripper_state != 2) return std::nullopt;
  Report out;
  out.phase = "PICK";
  out.state = "LID_GRIPPED";
  return out;
}

}  // namespace packing
