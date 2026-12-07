#include "pose_store.hpp"

#include <fstream>
#include <iostream>

namespace fr5 {

void PoseStore::Load() {
  poses_.clear();
  std::ifstream in(path_);
  std::string line;
  while (std::getline(in, line)) {
    if (line.empty() || line == TaughtPose::CsvHeader()) continue;
    TaughtPose pose;
    if (TaughtPose::FromCsv(line, pose))
      poses_.push_back(pose);
    else
      std::cerr << "[경고] " << path_ << " 에서 읽을 수 없는 줄을 건너뜁니다: " << line << "\n";
  }
}

bool PoseStore::Save() const {
  std::ofstream out(path_, std::ios::trunc);
  if (!out) {
    std::cerr << "[오류] 파일을 쓸 수 없습니다: " << path_ << "\n";
    return false;
  }
  out << TaughtPose::CsvHeader() << "\n";
  for (const auto& p : poses_) out << p.ToCsv() << "\n";
  return static_cast<bool>(out);
}

const TaughtPose* PoseStore::Find(const std::string& name) const {
  for (const auto& p : poses_)
    if (p.name == name) return &p;
  return nullptr;
}

bool PoseStore::Upsert(const TaughtPose& pose) {
  for (auto& p : poses_)
    if (p.name == pose.name) {
      p = pose;
      return true;
    }
  poses_.push_back(pose);
  return false;
}

}  // namespace fr5
