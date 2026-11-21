// 티칭 자세를 CSV 파일로 읽고 쓰는 저장소. 로봇과 통신하지 않는다.
#pragma once
#include <string>
#include <vector>

#include "taught_pose.hpp"

namespace fr5 {

class PoseStore {
 public:
  explicit PoseStore(std::string path) : path_(std::move(path)) {}

  // 파일이 없으면 빈 목록으로 시작한다. 읽을 수 없는 줄은 건너뛰고 경고를 낸다.
  void Load();
  // 목록 전체를 파일에 쓴다 (헤더 포함).
  bool Save() const;

  const TaughtPose* Find(const std::string& name) const;
  // 같은 이름이 있으면 덮어쓰고 true, 없으면 추가하고 false.
  bool Upsert(const TaughtPose& pose);

  const std::vector<TaughtPose>& poses() const { return poses_; }
  const std::string& path() const { return path_; }

 private:
  std::string path_;
  std::vector<TaughtPose> poses_;
};

}  // namespace fr5
