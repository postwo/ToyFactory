// 꼬치 꽂기 도구: 가르친 자세로 과일을 집어 꼬챙이에 살짝 넣고 놓는다 (로봇이 움직인다!).
//
// 과일마다 자세 두 개를 쓴다 (taught_poses.csv).
//   집는 자세  과일을 잡는 바로 그 자세 (예: grasp_blueberry_kitbox)
//   진입 자세  과일 구멍에 꼬챙이가 살짝 들어간 자세. 여기서 그리퍼를 연다
// 어떤 자세를 쓸지는 --fruit/--fruits 로 config/skewer_recipes.yaml 에서 고르거나, --grasp/--entry 로 직접 준다.
// 옆으로 움직일 때는 항상 이동 높이(두 자세 중 높은 z + --clearance)에서만 움직이고, 하강·상승은 수직 직선이다.
//
// 집기는 팀의 tray_pick_tool(접근 → 잡기 → 15 mm 확인 → 상승)을 고치지 않고 그대로 실행한다. 그 도구는 그리퍼를 수직으로만 쓰므로
// 가르친 집는 자세에서는 x, y, z, rz 만 쓴다. 이 도구는 잡은 뒤의 이동·삽입·놓기를 맡는다.
//
// 하위 명령
//   plan      이동 순서만 출력한다 (로봇 연결 없음)
//   check     로봇에 연결해 꼬챙이 쪽 지점에 닿는지 확인한다 (움직이지 않음)
//   pick      tray_pick_tool pick 을 실행한다 (--confirm-motion 이 없으면 계획만 보여 준다)
//   move      잡은 채 꼬챙이 위 이동 높이로 간다
//   insert    수직으로 내려 진입 자세까지 간다
//   release   그리퍼를 열고 수직으로 올라온다
//   place     move → insert → release
//   run       --fruits 순서대로 과일마다 pick 다음 place 를 한다
// plan·check 를 뺀 명령은 --confirm-motion 이 있어야 움직인다. 앞 단계 자리에 있지 않으면 움직이지 않는다.
// --pause-insert: 삽입 직전에 멈춘다. 그동안 손으로 x, y 를 맞추면(--max-adjust 안) 그 자리에서 수직으로 넣는다.
// 주의: 이동 중 Ctrl+C 로는 팔이 멈춘다고 보장할 수 없다. 급하면 비상정지를 누른다.
//
// 실행 예: ./build/skewer_tool plan --skewer 1 --fruits blueberry,grape
//          ./build/skewer_tool run --skewer 1 --fruits blueberry,grape --pause-insert --auto-mode --confirm-motion
#include <sys/wait.h>
#include <unistd.h>

#include <cmath>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

#include "command_line.hpp"
#include "gripper_controller.hpp"
#include "motion_controller.hpp"
#include "pose_store.hpp"
#include "robot_session.hpp"
#include "skewer_plan.hpp"
#include "skewer_recipe.hpp"

namespace {

void PrintPose(const char* what, const DescPose& p) {
  std::cout << std::fixed << std::setprecision(1) << "  " << what << ": x " << p.tran.x << " y " << p.tran.y << " z "
            << p.tran.z << " | rx " << p.rpy.rx << " ry " << p.rpy.ry << " rz " << p.rpy.rz << std::endl;
}

struct Job {
  std::string name;
  fr5::SkewerPlan plan;
  int force_percent;
};

// 같은 폴더의 도구를 인자 목록 그대로 실행하고 종료 코드를 돌려준다 (셸을 거치지 않는다).
int RunSibling(const std::string& program, std::vector<std::string> args) {
  const auto path = (std::filesystem::read_symlink("/proc/self/exe").parent_path() / program).string();
  args.insert(args.begin(), path);
  std::vector<char*> argv;
  for (std::string& a : args) argv.push_back(a.data());
  argv.push_back(nullptr);
  std::cout.flush();
  const pid_t pid = fork();
  if (pid == 0) {
    execv(path.c_str(), argv.data());
    std::cerr << "[오류] 실행할 수 없습니다: " << path << " (cmake --build build 로 빌드했는지 확인)\n";
    _exit(127);
  }
  int status = 0;
  if (pid < 0 || waitpid(pid, &status, 0) < 0 || !WIFEXITED(status)) return 1;
  return WEXITSTATUS(status);
}

class SkewerTool {
 public:
  explicit SkewerTool(const fr5::CommandLine& cli) : cli_(cli) {}

  int Run() {
    const std::string& cmd = cli_.command();
    const bool step = cmd == "move" || cmd == "insert" || cmd == "release" || cmd == "place";
    if (!step && cmd != "plan" && cmd != "check" && cmd != "pick" && cmd != "run") {
      std::cerr << "[오류] 알 수 없는 명령: " << cmd << "\n";
      return 2;
    }
    if (!ReadSettings() || !ReadJobs()) return 2;
    if ((step || cmd == "pick") && jobs_.size() != 1) {
      std::cerr << "[오류] " << cmd << " 는 과일 하나만 받습니다. 여러 개는 run 을 쓰세요.\n";
      return 2;
    }
    for (const Job& job : jobs_) Print(job);
    if (cmd == "plan") return 0;
    if (cmd == "pick") return Pick(jobs_.front());
    if (cmd != "check" && !cli_.Flag("confirm-motion")) {
      std::cerr << "[안내] " << cmd << " 은 로봇을 움직입니다. 주변을 확인하고 --confirm-motion 을 붙이세요.\n";
      return 2;
    }
    if (cmd == "run") return RunAll();

    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    fr5::MotionController motion(session.robot());
    Job job = jobs_.front();
    bool ok = cmd == "check" || !cli_.Flag("auto-mode") || motion.SwitchToAutoMode();
    for (const Job& each : jobs_) ok = ok && Check(motion, each);
    if (ok && cmd != "check") {
      fr5::GripperOptions options;
      options.index = cli_.GetInt("index");
      options.vel_percent = cli_.GetInt("gripper-vel");
      options.force_percent = job.force_percent;
      fr5::GripperController gripper(session.robot(), options);
      const bool all = cmd == "place";
      if (ok && (all || cmd == "move")) ok = MoveToSkewer(motion, gripper, job.plan);
      if (ok && cli_.Flag("pause-insert") && (all || cmd == "insert")) ok = PauseAndAdjust(motion, job.plan);
      if (ok && (all || cmd == "insert")) ok = Insert(motion, gripper, job.plan);
      if (ok && (all || cmd == "release")) ok = Release(motion, gripper, job.plan);
    }
    session.Exit(ok ? 0 : 1);
  }

 private:
  // 팀의 tray_pick_tool 에 넘길 인자. 작업박스용 환경 변수가 섞이지 않게 값을 모두 직접 준다.
  std::vector<std::string> PickArgs(const Job& job) const {
    const fr5::KitRange kit = fr5::LoadKitRange(cli_.GetString("recipes"));
    const DescPose& pick = job.plan.pick;
    const double floor_z = pick.tran.z - kit.floor_margin;
    auto value = [](const char* name, double v) { return "--" + std::string(name) + "=" + std::to_string(v); };
    std::vector<std::string> args = {"pick", value("x", pick.tran.x), value("y", pick.tran.y),
        value("yaw", pick.rpy.rz), value("grasp-z", pick.tran.z), value("floor-z", floor_z),
        value("hover-clear", job.plan.entry_up.tran.z - floor_z), value("tray-x-min", kit.x_min),
        value("tray-x-max", kit.x_max), value("tray-y-min", kit.y_min), value("tray-y-max", kit.y_max),
        "--vel=" + std::to_string(vel_), "--vel-max=" + cli_.GetString("vel-max"), "--open=" + std::to_string(open_),
        "--force=" + std::to_string(job.force_percent), "--gripper-vel=" + cli_.GetString("gripper-vel"),
        "--index=" + cli_.GetString("index")};
    if (!cli_.GetString("ip").empty()) args.push_back("--ip=" + cli_.GetString("ip"));
    if (cli_.Flag("auto-mode")) args.push_back("--auto-mode");
    if (cli_.Flag("confirm-motion")) args.push_back("--confirm-motion");
    return args;
  }

  int Pick(const Job& job) const { return RunSibling("tray_pick_tool", PickArgs(job)); }

  // 과일마다 집기(tray_pick_tool) 다음 꽂기(이 도구의 place)를 따로 실행한다. 로봇 접속은 한 번에 하나다.
  int RunAll() const {
    for (size_t i = 0; i < jobs_.size(); ++i) {
      const Job& job = jobs_[i];
      std::cout << "===== " << i + 1 << "/" << jobs_.size() << " " << job.name << " =====" << std::endl;
      if (const int rc = Pick(job)) return rc;
      std::vector<std::string> args = {"place", "--fruit=" + job.name, "--confirm-motion"};
      for (const char* name : {"ip", "pose-file", "recipes", "skewer", "clearance", "vel", "open", "index", "gripper-vel",
                               "max-adjust", "near-mm", "near-deg"}) {
        if (!cli_.GetString(name).empty()) args.push_back("--" + std::string(name) + "=" + cli_.GetString(name));
      }
      for (const char* flag : {"auto-mode", "pause-insert"}) {
        if (cli_.Flag(flag)) args.push_back("--" + std::string(flag));
      }
      if (const int rc = RunSibling("skewer_tool", args)) return rc;
    }
    return 0;
  }

  bool ReadSettings() {
    near_mm_ = cli_.GetDouble("near-mm");
    near_deg_ = cli_.GetDouble("near-deg");
    max_adjust_ = cli_.GetDouble("max-adjust");
    vel_ = cli_.GetInt("vel");
    if (vel_ < 1 || vel_ > cli_.GetInt("vel-max")) {
      std::cerr << "[오류] --vel 은 1~" << cli_.GetInt("vel-max") << " 범위만 허용합니다.\n";
      return false;
    }
    open_ = cli_.GetInt("open");
    const int open_min = cli_.GetInt("open-min");
    if (open_ < open_min || open_ > 100) {
      std::cerr << "[오류] --open 은 " << open_min << "~100 입니다.\n";
      return false;
    }
    const double clearance = cli_.GetDouble("clearance"), low = cli_.GetDouble("clearance-min"),
                 high = cli_.GetDouble("clearance-max");
    if (clearance < low || clearance > high) {
      std::cerr << "[오류] --clearance 는 " << low << "~" << high << " mm 입니다.\n";
      return false;
    }
    return true;
  }

  bool ReadJobs() {
    fr5::PoseStore store(cli_.GetString("pose-file"));
    store.Load();
    std::vector<std::string> fruits = fr5::SplitNames(cli_.GetString("fruits"));
    if (!cli_.GetString("fruit").empty()) fruits.push_back(cli_.GetString("fruit"));
    const int skewer = cli_.GetInt("skewer");
    if (!fruits.empty()) {
      if (!cli_.GetString("grasp").empty() || !cli_.GetString("entry").empty()) {
        std::cerr << "[오류] --fruit(s) 와 --grasp/--entry 는 함께 쓰지 않습니다.\n";
        return false;
      }
      if (fruits.size() > 1 && (!cli_.GetString("x").empty() || !cli_.GetString("y").empty())) {
        std::cerr << "[오류] --x/--y 는 과일 하나일 때만 씁니다.\n";
        return false;
      }
      for (const std::string& fruit : fruits) {
        const fr5::SkewerRecipe recipe = fr5::LoadSkewerRecipe(cli_.GetString("recipes"), fruit, skewer);
        if (!AddJob(store, fruit, recipe.grasp, recipe.entry, recipe.force_percent)) return false;
      }
      return true;
    }
    if (cli_.GetString("grasp").empty()) {
      std::cerr << "[오류] --fruits <이름,...> 또는 --grasp <집는 자세 이름> 이 필요합니다.\n";
      return false;
    }
    const std::string entry = cli_.GetString("entry").empty() ? "skewer" + std::to_string(skewer) + "_entry"
                                                             : cli_.GetString("entry");
    return AddJob(store, cli_.GetString("grasp"), cli_.GetString("grasp"), entry, cli_.GetInt("force"));
  }

  bool AddJob(const fr5::PoseStore& store, const std::string& name, const std::string& grasp_name,
              const std::string& entry_name, int force) {
    const fr5::TaughtPose* grasp = store.Find(grasp_name);
    const fr5::TaughtPose* entry = store.Find(entry_name);
    if (!grasp || !entry) {
      std::cerr << "[오류] 저장된 자세가 없습니다: " << (grasp ? entry_name : grasp_name) << "\n";
      return false;
    }
    DescPose pick = grasp->tcp;
    // 카메라로 구한 위치로 x, y 를 바꿔 집을 수 있다. 높이와 방향은 가르친 값을 그대로 쓴다.
    if (!cli_.GetString("x").empty()) pick.tran.x = cli_.GetDouble("x");
    if (!cli_.GetString("y").empty()) pick.tran.y = cli_.GetDouble("y");
    const double moved = std::hypot(pick.tran.x - grasp->tcp.tran.x, pick.tran.y - grasp->tcp.tran.y);
    if (moved > cli_.GetDouble("max-offset")) {
      std::cerr << "[오류] --x/--y 가 가르친 자리에서 " << moved << " mm 떨어져 있습니다 (허용 --max-offset "
                << cli_.GetDouble("max-offset") << " mm). 움직이지 않았습니다.\n";
      return false;
    }
    jobs_.push_back({name, fr5::MakeSkewerPlan(pick, entry->tcp, cli_.GetDouble("clearance")), force});
    return true;
  }

  void Print(const Job& job) const {
    std::cout << job.name << ": 이동 순서 (속도 " << vel_ << "%, 그리퍼 열림 " << open_ << "%, 힘 " << job.force_percent
              << "%)\n";
    std::cout << std::fixed << std::setprecision(1) << "  1 pick    (tray_pick_tool, 수직): x " << job.plan.pick.tran.x
              << " y " << job.plan.pick.tran.y << " 잡는 z " << job.plan.pick.tran.z << " rz " << job.plan.pick.rpy.rz
              << " -> z " << job.plan.entry_up.tran.z << " 까지 상승\n";
    PrintPose("2 move    꼬챙이 위  ", job.plan.entry_up);
    PrintPose("3 insert  진입 자리  ", job.plan.entry);
    PrintPose("4 release 놓고 올라옴", job.plan.entry_up);
  }

  bool Check(fr5::MotionController& motion, const Job& job) {
    const struct { const char* name; const DescPose& pose; } points[] = {{"꼬챙이 위", job.plan.entry_up},
        {"진입 자리", job.plan.entry}};
    for (const auto& point : points) {
      if (!motion.HasIkSolution(point.pose)) {
        std::cerr << "[오류] " << job.name << ": " << point.name << "에 닿지 않습니다 (역운동학 해 없음).\n";
        return false;
      }
    }
    std::cout << job.name << ": 꼬챙이 쪽 지점에 닿습니다. (집는 쪽은 tray_pick_tool 이 확인)\n";
    return true;
  }

  bool MoveLine(fr5::MotionController& motion, const DescPose& target, const char* what) {
    std::cout << "[이동] " << what << std::endl;
    PrintPose("목표", target);
    return motion.MoveLinearTo(target, vel_);
  }

  bool Current(fr5::MotionController& motion, DescPose& out) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return false;
    out = now.tcp;
    return true;
  }

  bool RequireAt(fr5::MotionController& motion, const DescPose& expected, const char* previous) {
    DescPose now;
    if (!Current(motion, now)) return false;
    if (fr5::IsNear(now, expected, near_mm_, near_deg_)) return true;
    std::cerr << "[오류] " << previous << " 을(를) 마친 자리에 있지 않습니다. 움직이지 않았습니다.\n";
    PrintPose("현재", now);
    PrintPose("필요", expected);
    return false;
  }

  bool RequireHolding(fr5::GripperController& gripper) {
    int position = -1, state = -1;
    if (!gripper.ReadSettled(position, state)) return false;
    if (state == fr5::kObjectCaught) return true;
    std::cerr << "[오류] 과일을 잡고 있지 않습니다 (그리퍼 " << position << "%, 상태 " << state << "). 멈춥니다.\n";
    return false;
  }

  bool MoveToSkewer(fr5::MotionController& motion, fr5::GripperController& gripper, const fr5::SkewerPlan& plan) {
    if (!RequireHolding(gripper)) return false;
    DescPose now;
    if (!Current(motion, now)) return false;
    if (now.tran.z < plan.entry_up.tran.z - near_mm_) {
      std::cerr << "[오류] 이동 높이(z " << plan.entry_up.tran.z << ")보다 낮아 옆으로 움직이지 않습니다.\n";
      return false;
    }
    return MoveLine(motion, plan.entry_up, "꼬챙이 위로") && RequireHolding(gripper);
  }

  bool Insert(fr5::MotionController& motion, fr5::GripperController& gripper, const fr5::SkewerPlan& plan) {
    if (!RequireHolding(gripper) || !RequireAt(motion, plan.entry_up, "move")) return false;
    return MoveLine(motion, plan.entry, "진입 자리로 수직 하강") && RequireHolding(gripper);
  }

  bool Release(fr5::MotionController& motion, fr5::GripperController& gripper, const fr5::SkewerPlan& plan) {
    if (!RequireAt(motion, plan.entry, "insert")) return false;
    if (!gripper.MoveAndWait(open_)) return false;
    return MoveLine(motion, plan.entry_up, "수직으로 빠져나오기");
  }

  // 삽입 직전에 멈춘다. 그동안 손으로 맞춘 x, y·방향을 받아 그 자리에서 수직으로 넣는다.
  bool PauseAndAdjust(fr5::MotionController& motion, fr5::SkewerPlan& plan) {
    std::cout << "[대기] 꼬챙이와 구멍을 확인하세요. 필요하면 손으로 x, y 를 맞춘 뒤 Enter (q + Enter 는 중단): " << std::flush;
    std::string answer;
    if (!std::getline(std::cin, answer) || answer == "q") {
      std::cerr << "\n[중단] 과일을 잡은 채 멈춥니다.\n";
      return false;
    }
    if (cli_.Flag("auto-mode") && !motion.SwitchToAutoMode()) return false;  // 손으로 옮기려면 수동 모드였을 수 있다
    DescPose now;
    if (!Current(motion, now)) return false;
    const double moved = std::hypot(now.tran.x - plan.entry_up.tran.x, now.tran.y - plan.entry_up.tran.y);
    if (moved > max_adjust_ || now.tran.z < plan.entry.tran.z + near_mm_) {
      std::cerr << "[오류] 맞춘 위치가 너무 벗어났거나(수평 " << moved << " mm, 허용 " << max_adjust_
                << ") 이미 진입 높이입니다. 움직이지 않았습니다.\n";
      return false;
    }
    std::cout << "손으로 맞춘 양: 수평 " << moved << " mm" << std::endl;
    plan.entry_up = now;
    plan.entry = fr5::AtHeight(now, plan.entry.tran.z);
    return true;
  }

  const fr5::CommandLine& cli_;
  std::vector<Job> jobs_;
  double near_mm_ = 0, near_deg_ = 0, max_adjust_ = 0;
  int vel_ = 10;
  int open_ = 100;
};

}  // namespace

int main(int argc, char** argv) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("pose-file", "자세를 저장한 CSV", "FR5_POSE_FILE", "taught_poses.csv")
      .AddValue("skewer", "꼬챙이 번호", "", "1")
      .AddValue("recipes", "과일별 자세 YAML", "FR5_SKEWER_RECIPES", "config/skewer_recipes.yaml")
      .AddValue("fruit", "과일 이름 하나", "", "")
      .AddValue("fruits", "과일 이름 목록 (쉼표, 꽂는 순서)", "", "")
      .AddValue("grasp", "집는 자세 이름 (--fruit 없이 직접 줄 때)", "", "")
      .AddValue("entry", "진입 자세 이름 (비우면 skewer<N>_entry)", "", "")
      .AddValue("max-adjust", "--pause-insert 중 손으로 맞춰도 되는 수평 거리 [mm]", "FR5_SKEWER_MAX_ADJUST", "20")
      .AddValue("x", "집는 x [mm] (비우면 가르친 값)", "", "")
      .AddValue("y", "집는 y [mm] (비우면 가르친 값)", "", "")
      .AddValue("max-offset", "--x/--y 가 가르친 자리에서 벗어나도 되는 거리 [mm]", "FR5_SKEWER_MAX_OFFSET", "40")
      .AddValue("clearance", "이동 높이 = 두 자세 중 높은 z + 이 값 [mm]", "FR5_SKEWER_CLEARANCE", "60")
      .AddValue("clearance-min", "--clearance 최소 [mm]", "FR5_SKEWER_CLEARANCE_MIN", "30")
      .AddValue("clearance-max", "--clearance 최대 [mm]", "FR5_SKEWER_CLEARANCE_MAX", "150")
      .AddValue("near-mm", "앞 단계 자리로 보는 위치 오차 [mm]", "FR5_SKEWER_NEAR_MM", "3")
      .AddValue("near-deg", "앞 단계 자리로 보는 방향 오차 [deg]", "FR5_SKEWER_NEAR_DEG", "2")
      .AddValue("vel", "이동 속도 [%]", "FR5_SKEWER_VEL", "10")
      .AddValue("vel-max", "허용하는 최대 속도 [%] (안전 한도)", "FR5_MOTION_VEL_MAX", "30")
      .AddValue("open", "그리퍼 열림 [%]", "FR5_SKEWER_OPEN", "100")
      .AddValue("open-min", "--open 최소 [%]", "FR5_SKEWER_OPEN_MIN", "20")
      .AddValue("index", "그리퍼 번호 (이 장비는 1)", "FR5_GRIPPER_INDEX", "1")
      .AddValue("gripper-vel", "그리퍼 속도 [%]", "FR5_SKEWER_GRIPPER_VEL", "20")
      .AddValue("force", "그리퍼 힘 [%]", "FR5_GRIPPER_FORCE", "30")
      .AddFlag("confirm-motion", "이동을 실제로 실행한다")
      .AddFlag("auto-mode", "이동 전에 오류를 지우고 자동 모드로 바꾼다")
      .AddFlag("pause-insert", "삽입 직전에 멈추고 손으로 맞출 수 있게 한다")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  if (cli.Flag("help") || cli.command().empty()) {
    std::cerr << "사용법: skewer_tool plan|check|pick|move|insert|release|place|run --skewer <N> --fruits <이름,...>\n"
              << cli.Help();
    return cli.Flag("help") ? 0 : 2;
  }
  try {
    return SkewerTool(cli).Run();
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    return 2;
  }
}
