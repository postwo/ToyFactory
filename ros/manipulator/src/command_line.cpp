#include "command_line.hpp"

#include <boost/program_options.hpp>
#include <cstdlib>
#include <sstream>

namespace po = boost::program_options;

namespace fr5 {

CommandLine& CommandLine::AddValue(const std::string& name, const std::string& description,
                                   const std::string& env_name, const std::string& default_value) {
  value_specs_.push_back({name, description, env_name, default_value});
  return *this;
}

CommandLine& CommandLine::AddFlag(const std::string& name, const std::string& description) {
  flag_specs_.push_back({name, description});
  return *this;
}

namespace {

// 값이 있는 옵션의 설명 문구에 환경 변수와 기본값을 덧붙인다.
std::string Describe(const std::string& description, const std::string& env_name, const std::string& def) {
  std::string out = description;
  if (!env_name.empty()) out += " [환경 변수 " + env_name + "]";
  if (!def.empty()) out += " (기본 " + def + ")";
  return out;
}

}  // namespace

bool CommandLine::Parse(int argc, char** argv) {
  po::options_description visible("옵션");
  for (const auto& v : value_specs_)
    visible.add_options()(v.name.c_str(), po::value<std::string>(),
                          Describe(v.description, v.env_name, v.default_value).c_str());
  for (const auto& f : flag_specs_) visible.add_options()(f.name.c_str(), f.description.c_str());

  po::options_description hidden;
  hidden.add_options()("positional", po::value<std::vector<std::string>>());
  po::options_description all;
  all.add(visible).add(hidden);
  po::positional_options_description positional;
  positional.add("positional", -1);

  po::variables_map vm;
  try {
    po::store(po::command_line_parser(argc, argv).options(all).positional(positional).run(), vm);
    po::notify(vm);
  } catch (const po::error& e) {
    error_ = e.what();
    return false;
  }

  values_.clear();
  flags_.clear();
  for (const auto& v : value_specs_) {
    if (vm.count(v.name)) {
      values_[v.name] = vm[v.name].as<std::string>();
    } else if (const char* env = v.env_name.empty() ? nullptr : std::getenv(v.env_name.c_str())) {
      values_[v.name] = env;
    } else {
      values_[v.name] = v.default_value;
    }
  }
  for (const auto& f : flag_specs_)
    if (vm.count(f.name)) flags_.insert(f.name);

  command_.clear();
  args_.clear();
  if (vm.count("positional")) {
    const auto& pos = vm["positional"].as<std::vector<std::string>>();
    command_ = pos.front();
    args_.assign(pos.begin() + 1, pos.end());
  }
  return true;
}

std::string CommandLine::Help() const {
  po::options_description visible("옵션");
  for (const auto& v : value_specs_)
    visible.add_options()(v.name.c_str(), po::value<std::string>(),
                          Describe(v.description, v.env_name, v.default_value).c_str());
  for (const auto& f : flag_specs_) visible.add_options()(f.name.c_str(), f.description.c_str());
  std::ostringstream out;
  out << visible;
  return out.str();
}

const std::string& CommandLine::GetString(const std::string& name) const {
  auto it = values_.find(name);
  if (it == values_.end()) throw std::invalid_argument("등록되지 않은 옵션: " + name);
  return it->second;
}

int CommandLine::GetInt(const std::string& name) const {
  const std::string& text = GetString(name);
  try {
    size_t used = 0;
    int value = std::stoi(text, &used);
    if (used != text.size()) throw std::invalid_argument(text);
    return value;
  } catch (const std::exception&) {
    throw std::invalid_argument("--" + name + " 는 정수여야 합니다: '" + text + "'");
  }
}

double CommandLine::GetDouble(const std::string& name) const {
  const std::string& text = GetString(name);
  try {
    size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size()) throw std::invalid_argument(text);
    return value;
  } catch (const std::exception&) {
    throw std::invalid_argument("--" + name + " 는 숫자여야 합니다: '" + text + "'");
  }
}

}  // namespace fr5
