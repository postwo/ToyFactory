// 과일별 집기 자세·삽입 자세·그리퍼 힘을 YAML 에서 읽는다. 로봇과 통신하지 않는다.
#pragma once
#include <string>
#include <vector>

namespace fr5 {

struct SkewerRecipe {
  std::string fruit, grasp, entry;  // grasp·entry 는 저장 자세 이름
  int force_percent = 30;
};

// 파일이 없거나, 과일·꼬챙이 조합이 없거나, 값이 빠져 있으면 std::runtime_error.
SkewerRecipe LoadSkewerRecipe(const std::string& path, const std::string& fruit, int skewer);

struct KitRange {
  double x_min = 0, x_max = 0, y_min = 0, y_max = 0, floor_margin = 0;
};

// 레시피 파일의 kit 항목. 빠진 값이 있으면 std::runtime_error.
KitRange LoadKitRange(const std::string& path);

// "blueberry,grape" 를 이름 목록으로 나눈다. 빈 칸은 버린다.
std::vector<std::string> SplitNames(const std::string& text);

}  // namespace fr5
