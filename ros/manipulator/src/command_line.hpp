// 명령줄 옵션과 환경 변수를 한 곳에서 해석하는 클래스 (Boost.Program_options 사용).
//
// 값 우선순위: 명령줄 옵션 > 환경 변수 > 기본값.
// 사용 형태: <실행파일> <명령> [인자...] [--옵션 값] [--플래그]
//
// 도구마다 AddValue / AddFlag 로 쓰는 옵션을 등록한 뒤 Parse 를 부른다.
#pragma once
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

namespace fr5 {

class CommandLine {
 public:
  // 값을 받는 옵션. env_name 이 비어 있으면 환경 변수는 보지 않는다.
  CommandLine& AddValue(const std::string& name, const std::string& description, const std::string& env_name,
                        const std::string& default_value);
  // 값이 없는 스위치 옵션 (예: --confirm-motion).
  CommandLine& AddFlag(const std::string& name, const std::string& description);

  // 해석에 실패하면 false 를 돌려주고 error() 에 이유를 남긴다.
  bool Parse(int argc, char** argv);

  const std::string& error() const { return error_; }
  // 등록한 옵션 설명 (사용법 출력용).
  std::string Help() const;

  const std::string& command() const { return command_; }
  const std::vector<std::string>& args() const { return args_; }
  bool Flag(const std::string& name) const { return flags_.count(name) > 0; }
  const std::string& GetString(const std::string& name) const;
  // 정수가 아니면 std::invalid_argument 를 던진다.
  int GetInt(const std::string& name) const;
  // 숫자가 아니면 std::invalid_argument 를 던진다.
  double GetDouble(const std::string& name) const;

 private:
  struct ValueSpec {
    std::string name, description, env_name, default_value;
  };
  struct FlagSpec {
    std::string name, description;
  };

  std::vector<ValueSpec> value_specs_;
  std::vector<FlagSpec> flag_specs_;
  std::map<std::string, std::string> values_;
  std::set<std::string> flags_;
  std::string command_;
  std::vector<std::string> args_;
  std::string error_;
};

}  // namespace fr5
