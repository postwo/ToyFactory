// 과일을 집어 고정 웹캠으로 좌우를 맞추며 꼬챙이에 넣는다 (로봇이 움직인다!).
//
//   plan  --fruit blueberry --skewer 1                       계획만 (로봇·카메라 연결 없음)
//   look  --fruit blueberry --skewer 1 [--image 사진.jpg]     카메라(또는 사진)의 구멍·막대만 본다 (로봇 연결 없음)
//   run   --fruit blueberry --skewer 1 [--x mm --y mm] --auto-mode --confirm-motion
// --x --y 는 손목 카메라(locate_yolo)로 구한 이번 집는 위치(보정값 포함)다. 없으면 설정의 grasp_tcp 를 쓴다.
//
// run 은 이동 높이(과일의 travel_z 근처)에서 시작한다. 집기 직전과 그리퍼를 열기 직전에 Enter 를 기다린다.
// 로봇 접속은 한 곳만 되므로 fr5_server 와 웹 화면을 끈다. 카메라는 ros/vision/webcam_view.py 창을 켜 둔다.
// Ctrl+C 는 이미 시작한 이동을 멈춘다고 보장하지 못한다. 위험하면 비상정지를 누른다.
#include <iostream>
#include <opencv2/imgcodecs.hpp>

#include "command_line.hpp"
#include "fr5_ports.hpp"
#include "insert_task.hpp"
#include "robot_session.hpp"

namespace {

int Look(const insert::Recipe& recipe, const std::string& image) {
  insert::Observation seen;
  if (image.empty()) {
    seen = insert::WebcamCamera(recipe, "").Observe(recipe.fruit.hole_hint);
  } else {
    const cv::Mat bgr = cv::imread(image);
    if (bgr.empty()) throw std::runtime_error("사진을 읽지 못했습니다: " + image);
    seen = insert::WebcamCamera::Analyze(bgr, recipe, recipe.fruit.hole_hint);
  }
  const insert::Alignment alignment(recipe.alignment);
  std::cout << "막대 x(v=600) " << seen.rod.XAt(600) << " px\n";
  if (const auto offset = alignment.HoleOffsetPx(seen))
    std::cout << "구멍 (" << seen.hole->u << ", " << seen.hole->v << "), 막대선과 차이 " << *offset
              << " px -> y 보정 " << alignment.CorrectionForOffset(*offset) << " mm\n";
  else
    std::cout << "구멍 없음 (hole_hint 를 확인하세요)\n";
  return 0;
}

int Move(const insert::Recipe& recipe, const fr5::CommandLine& cli) {
  insert::WebcamCamera camera(recipe, cli.GetString("save-dir"));  // 로봇보다 먼저 연다
  insert::ConsoleOperator user;
  fr5::RobotSession session(cli.GetString("ip"));
  if (!session.Connect()) return 1;
  fr5::MotionController motion(session.robot());
  fr5::GripperOptions options;
  options.index = cli.GetInt("index");
  options.vel_percent = cli.GetInt("gripper-vel");
  options.force_percent = cli.GetInt("force");
  fr5::GripperController gripper_control(session.robot(), options);
  fr5::PoseStore poses(cli.GetString("pose-file"));
  poses.Load();
  int rc = 1;
  try {
    if (!motion.RequireExpectedTool()) session.Exit(1);
    if (cli.Flag("auto-mode") && !motion.SwitchToAutoMode()) session.Exit(1);
    insert::Fr5Arm arm(session.robot(), motion, poses);
    insert::Fr5Gripper gripper(gripper_control);
    insert::InsertTask(recipe, arm, gripper, camera, user).Run();
    std::cout << "완료\n";
    rc = 0;
  } catch (const std::exception& e) {
    std::cerr << "[중단] " << e.what() << "\n";
  }
  session.Exit(rc);
}

}  // namespace

int main(int argc, char** argv) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("pose-file", "저장 자세 CSV", "FR5_POSE_FILE", "taught_poses.csv")
      .AddValue("recipes", "삽입 설정 YAML", "FR5_INSERT_RECIPES", "config/insert_recipes.yaml")
      .AddValue("fruit", "과일 이름", "", "")
      .AddValue("skewer", "꼬챙이 번호", "", "1")
      .AddValue("x", "이번 집는 x [mm] (비우면 설정값)", "", "")
      .AddValue("y", "이번 집는 y [mm] (비우면 설정값)", "", "")
      .AddValue("image", "look: 분석할 사진 (비우면 웹캠)", "", "")
      .AddValue("save-dir", "run: 본 화면을 저장할 폴더 (있어야 함)", "", "")
      .AddValue("index", "그리퍼 번호", "FR5_GRIPPER_INDEX", "1")
      .AddValue("gripper-vel", "그리퍼 속도 [%]", "", "20")
      .AddValue("force", "그리퍼 힘 [%]", "", "30")
      .AddFlag("auto-mode", "컨트롤러를 자동 모드로 바꾼다")
      .AddFlag("confirm-motion", "로봇을 실제로 움직인다")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  const std::string& command = cli.command();
  if (cli.Flag("help") || (command != "plan" && command != "look" && command != "run")) {
    std::cout << "사용법: insert_tool plan|look|run --fruit <이름> --skewer <번호>\n" << cli.Help();
    return cli.Flag("help") ? 0 : 2;
  }
  try {
    insert::Recipe recipe = insert::LoadRecipe(cli.GetString("recipes"), cli.GetString("pose-file"),
                                                     cli.GetString("fruit"), cli.GetInt("skewer"));
    if (!cli.GetString("x").empty()) recipe.fruit.grasp.x = cli.GetDouble("x");
    if (!cli.GetString("y").empty()) recipe.fruit.grasp.y = cli.GetDouble("y");
    if (command == "look") return Look(recipe, cli.GetString("image"));
    for (const auto& line : insert::InsertTask::Describe(recipe)) std::cout << line << "\n";
    if (command == "plan") return 0;
    if (!cli.Flag("confirm-motion")) {
      std::cerr << "[안내] run 은 로봇을 움직입니다. 주변을 확인하고 --confirm-motion 을 붙이세요.\n";
      return 2;
    }
    return Move(recipe, cli);
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    return 1;
  }
}
