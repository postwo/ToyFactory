// 대시보드가 읽는 /state_event 의 JSON 을 만든다. ROS 와 무관한 순수 함수.
// 약속은 dashboard/src/features/process/domain/events.ts 와 같다: {"code": "...", "stop_error_m": 0.012}
#pragma once

#include <cmath>
#include <iomanip>
#include <locale>
#include <optional>
#include <sstream>
#include <string>

namespace limo_state_machine
{
// code 는 영문 대문자 사건 이름만 넘긴다 (따옴표 처리를 하지 않는다).
// stop_error_m 이 없거나 숫자가 아니면 넣지 않는다. 0 으로 보내면 정확히 선 것처럼 보인다.
inline std::string state_event_json(
  const std::string & code, const std::optional<double> & stop_error_m = std::nullopt)
{
  std::ostringstream out;
  // 시스템 언어 설정에 따라 소수점이 쉼표가 되면 JSON 이 깨진다.
  out.imbue(std::locale::classic());
  out << "{\"code\":\"" << code << "\"";
  if (stop_error_m.has_value() && std::isfinite(*stop_error_m)) {
    out << ",\"stop_error_m\":" << std::fixed << std::setprecision(4) << *stop_error_m;
  }
  out << "}";
  return out.str();
}
}  // namespace limo_state_machine
