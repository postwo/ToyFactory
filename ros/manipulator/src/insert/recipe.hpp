// 삽입 설정(config/insert_recipes.yaml). 로봇과 통신하지 않는다.
#pragma once
#include <string>
#include <vector>

#include "alignment.hpp"
#include "detector.hpp"
#include "ports.hpp"

namespace insert {

struct Heights {  // TCP z [mm]
  double travel = 230;      // 꼬챙이 위 이동 높이
  double hover = 150;       // 과일 위 확인 높이
  double lift_check = 105;  // 집은 뒤 놓치지 않았는지 보는 높이
  double align = 195;       // 막대에 닿지 않고 재는 높이
};

struct Speeds {  // [%]
  int line = 5, joint = 10, insert = 3, turn = 8;
};

struct Camera {
  std::string device, frame_file;  // frame_file 이 있으면 장치를 열지 않고 보기 창이 쓰는 파일을 읽는다
  int width = 1280, height = 720;
  int focus = 52;                  // 자동 초점은 화면이 확대·축소돼 위치 측정이 흔들린다
};

struct Skewer {
  int number = 1;
  double rod_x = 0, rod_y = 0;  // 구멍이 손목 축에 있을 때 꽂히는 TCP x, y
  Tcp orientation;              // 삽입 방향 (x, y, z 는 쓰지 않는다)
  std::string reference_pose;
  double rotate_deg = 90;
};

struct FruitRecipe {
  std::string name;
  Tcp grasp;                   // 집는 자세 (x, y 는 실행 때 --x --y 로 바꾼다)
  double travel_z = 230;       // 이 손목 방향으로 닿는 이동 높이
  std::string reference_pose;  // 관절 해를 고를 때 기준이 되는 저장 자세
  Pixel hole_hint;             // 정렬 높이에서 밑구멍이 보이는 대략의 화면 위치
  std::vector<double> insert_steps;
};

struct Recipe {
  Camera camera;
  Heights heights;
  Speeds speeds;
  AlignmentSettings alignment;
  DetectorSettings detector;
  Skewer skewer;
  FruitRecipe fruit;
};

// 파일이 없거나, 과일·꼬챙이·자세가 없거나, 높이 순서가 틀리면 std::runtime_error.
Recipe LoadRecipe(const std::string& path, const std::string& pose_file, const std::string& fruit, int skewer);

}  // namespace insert
