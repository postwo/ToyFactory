#include "skewer_recipe.hpp"

#include <yaml-cpp/yaml.h>

#include <sstream>
#include <stdexcept>

namespace fr5 {

SkewerRecipe LoadSkewerRecipe(const std::string& path, const std::string& fruit, int skewer) {
  try {
    const YAML::Node root = YAML::LoadFile(path);
    const YAML::Node node = root["fruits"][fruit];
    if (!node) throw std::runtime_error("'" + fruit + "' 의 자세가 없습니다 (" + path + ")");
    const YAML::Node entry = node["entry"][std::to_string(skewer)];
    if (!entry) throw std::runtime_error("'" + fruit + "' 는 " + std::to_string(skewer) + "번 꼬챙이 자세가 없습니다");
    return {fruit, node["grasp"].as<std::string>(), entry.as<std::string>(), node["force"].as<int>()};
  } catch (const YAML::Exception& e) {
    throw std::runtime_error("레시피 파일을 읽을 수 없습니다 (" + path + "): " + e.what());
  }
}

KitRange LoadKitRange(const std::string& path) {
  try {
    const YAML::Node kit = YAML::LoadFile(path)["kit"];
    return {kit["x_min"].as<double>(), kit["x_max"].as<double>(), kit["y_min"].as<double>(), kit["y_max"].as<double>(),
            kit["floor_margin"].as<double>()};
  } catch (const YAML::Exception& e) {
    throw std::runtime_error("레시피 파일의 kit 항목을 읽을 수 없습니다 (" + path + "): " + e.what());
  }
}

std::vector<std::string> SplitNames(const std::string& text) {
  std::vector<std::string> names;
  std::stringstream stream(text);
  std::string name;
  while (std::getline(stream, name, ',')) {
    if (!name.empty()) names.push_back(name);
  }
  return names;
}

}  // namespace fr5
