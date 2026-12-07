#include "recipe.hpp"

#include <yaml-cpp/yaml.h>

#include <stdexcept>

#include "pose_store.hpp"

namespace insert {
namespace {

YAML::Node Need(const YAML::Node& node, const std::string& key) {
  if (!node[key]) throw std::runtime_error("설정에 '" + key + "' 가 없습니다");
  return node[key];
}

double Number(const YAML::Node& node, const std::string& key) { return Need(node, key).as<double>(); }

std::vector<double> Numbers(const YAML::Node& node, const std::string& key, size_t count) {
  const auto v = Need(node, key).as<std::vector<double>>();
  if (v.size() != count) throw std::runtime_error("'" + key + "' 는 값 " + std::to_string(count) + "개입니다");
  return v;
}

cv::Rect Rect(const YAML::Node& node, const std::string& key) {
  const auto v = Numbers(node, key, 4);
  return {int(v[0]), int(v[1]), int(v[2]), int(v[3])};
}

Tcp PoseByName(const fr5::PoseStore& store, const std::string& name) {
  const fr5::TaughtPose* pose = store.Find(name);
  if (!pose) throw std::runtime_error("저장 자세가 없습니다: " + name);
  const DescPose& p = pose->tcp;
  return {p.tran.x, p.tran.y, p.tran.z, p.rpy.rx, p.rpy.ry, p.rpy.rz};
}

// 하강 순서가 뒤바뀌면 막대 옆을 훑을 수 있으므로 실행 전에 거른다.
void CheckHeights(const Heights& h, const FruitRecipe& fruit) {
  if (!(h.align < h.travel && fruit.grasp.z < h.lift_check && h.lift_check < h.hover && h.hover < fruit.travel_z))
    throw std::runtime_error("높이는 align < travel, 집는 z < lift_check < hover < travel_z 순서여야 합니다");
  double above = h.align;
  for (double z : fruit.insert_steps) {
    if (z >= above || z < 150) throw std::runtime_error("insert_steps 는 align 아래에서 150 까지 계속 낮아져야 합니다");
    above = z;
  }
  if (fruit.insert_steps.empty()) throw std::runtime_error("insert_steps 가 비었습니다");
}

}  // namespace

Recipe LoadRecipe(const std::string& path, const std::string& pose_file, const std::string& fruit, int skewer) {
  const YAML::Node root = YAML::LoadFile(path);
  fr5::PoseStore store(pose_file);
  store.Load();
  Recipe r;

  const YAML::Node camera = Need(root, "camera");
  r.camera.device = Need(camera, "device").as<std::string>();
  r.camera.frame_file = camera["frame_file"] ? camera["frame_file"].as<std::string>() : "";
  r.camera.width = int(Number(camera, "width"));
  r.camera.height = int(Number(camera, "height"));
  r.camera.focus = int(Number(camera, "focus"));

  const YAML::Node h = Need(root, "heights");
  r.heights = {Number(h, "travel"), Number(h, "hover"), Number(h, "lift_check"), Number(h, "align")};
  const YAML::Node s = Need(root, "speeds");
  r.speeds = {int(Number(s, "line")), int(Number(s, "joint")), int(Number(s, "insert")), int(Number(s, "turn"))};

  const YAML::Node k = Need(Need(root, "skewers"), std::to_string(skewer));
  r.skewer.number = skewer;
  r.skewer.rod_x = Number(k, "rod_x");
  r.skewer.rod_y = Number(k, "rod_y");
  r.skewer.reference_pose = Need(k, "orientation_pose").as<std::string>();
  r.skewer.orientation = PoseByName(store, r.skewer.reference_pose);
  r.skewer.rotate_deg = Number(k, "rotate_deg");
  const auto j = Numbers(k, "jacobian", 4);
  r.alignment.jacobian = {j[0], j[1], j[2], j[3]};
  r.alignment.tolerance_px = Number(k, "tolerance_px");
  r.alignment.contact_row = Number(k, "contact_row");
  r.alignment.max_deflection_px = Number(k, "max_deflection_px");
  r.alignment.max_step_mm = Number(k, "max_step_mm");
  r.alignment.max_total_mm = Number(k, "max_total_mm");
  r.alignment.max_residual_px = Number(k, "max_residual_px");
  r.detector.rod_roi = Rect(k, "rod_roi");
  r.detector.watch_roi = Rect(k, "watch_roi");
  r.detector.still_roi = Rect(k, "still_roi");

  const YAML::Node node = Need(Need(root, "fruits"), fruit);
  r.fruit.name = fruit;
  r.fruit.reference_pose = Need(node, "reference_pose").as<std::string>();
  const auto g = Numbers(node, "grasp_tcp", 6);
  r.fruit.grasp = {g[0], g[1], g[2], g[3], g[4], g[5]};
  r.fruit.travel_z = Number(node, "travel_z");
  const auto hint = Numbers(node, "hole_hint", 2);
  r.fruit.hole_hint = {hint[0], hint[1]};
  r.fruit.insert_steps = Need(node, "insert_steps").as<std::vector<double>>();
  CheckHeights(r.heights, r.fruit);
  return r;
}

}  // namespace insert
