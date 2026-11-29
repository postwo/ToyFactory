// 과일 집기 경로를 MoveIt 으로 계획한다. 계획만 하며 로봇에 연결하지 않고 execute 를 부르지 않는다.
//
// 과일마다: 시작 자세 -> 과일 위(Pilz PTP, 실패하면 OMPL) -> 수직 하강(직선) -> 수직 상승(직선).
// 충돌 모델은 urdf(그리퍼·카메라)와 cell.yaml(작업대·LIMO·꼬챙이)이다.
// 결과는 화면에 요약하고, 관절 궤적을 <out_dir>/<과일>.csv 로 남긴다 (A 방식: 실행은 SDK 도구가 한다).
//
//   ros2 launch glr_arm plan.launch.py fruit:=all rviz:=true
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <map>
#include <string>
#include <thread>
#include <vector>

#include <geometry_msgs/msg/pose.hpp>
#include <moveit/move_group_interface/move_group_interface.h>
#include <moveit/planning_scene_interface/planning_scene_interface.h>
#include <moveit/robot_state/conversions.h>
#include <moveit/robot_trajectory/robot_trajectory.h>
#include <moveit/trajectory_processing/time_optimal_trajectory_generation.h>
#include <rclcpp/rclcpp.hpp>
#include <shape_msgs/msg/solid_primitive.hpp>

namespace {

using moveit::planning_interface::MoveGroupInterface;
constexpr char kGroup[] = "fairino5_v6_group";
constexpr char kTcp[] = "tool_tcp";
constexpr double kDeg = M_PI / 180.0;

template <typename T>
T Param(const rclcpp::Node::SharedPtr& node, const std::string& name) {
  T value;
  if (!node->get_parameter(name, value)) throw std::runtime_error("설정이 없습니다: " + name);
  return value;
}

moveit_msgs::msg::CollisionObject MakeObject(const std::string& id, uint8_t type, std::vector<double> dims,
                                             double x, double y, double z) {
  moveit_msgs::msg::CollisionObject object;
  object.header.frame_id = "base_link";
  object.id = id;
  shape_msgs::msg::SolidPrimitive shape;
  shape.type = type;
  shape.dimensions.assign(dims.begin(), dims.end());
  geometry_msgs::msg::Pose pose;
  pose.position.x = x;
  pose.position.y = y;
  pose.position.z = z;
  pose.orientation.w = 1.0;
  object.primitives.push_back(shape);
  object.primitive_poses.push_back(pose);
  object.operation = object.ADD;
  return object;
}

bool AddScene(const rclcpp::Node::SharedPtr& node) {
  using shape_msgs::msg::SolidPrimitive;
  const double table = Param<double>(node, "table_top_z");
  const double radius = Param<double>(node, "skewer_radius");
  const auto limo = Param<std::vector<double>>(node, "limo_box");
  std::vector<moveit_msgs::msg::CollisionObject> objects;
  // 로봇 밑동(원점 둘레)과 겹치지 않게 작업 쪽(-x, -y)만 덮는다
  objects.push_back(MakeObject("table", SolidPrimitive::BOX, {0.70, 1.10, 0.02}, -0.55, -0.35, table - 0.01));
  objects.push_back(
      MakeObject("limo", SolidPrimitive::BOX, {limo[3], limo[4], limo[5]}, limo[0], limo[1], limo[2]));
  for (const std::string id : {"skewer1", "skewer2"}) {
    const auto s = Param<std::vector<double>>(node, id);
    const double height = s[2] - table;
    objects.push_back(MakeObject(id, SolidPrimitive::CYLINDER, {height, radius}, s[0], s[1], table + height / 2));
  }
  moveit::planning_interface::PlanningSceneInterface scene;
  return scene.applyCollisionObjects(objects);
}

struct Segment {
  std::string name;
  moveit_msgs::msg::RobotTrajectory trajectory;
};

class PickPlanner {
 public:
  explicit PickPlanner(const rclcpp::Node::SharedPtr& node)
      : node_(node), group_(node, kGroup), model_(group_.getRobotModel()), start_(model_) {
    group_.setEndEffectorLink(kTcp);
    group_.setMaxVelocityScalingFactor(Param<double>(node, "velocity_scaling"));
    group_.setMaxAccelerationScalingFactor(Param<double>(node, "velocity_scaling"));
    group_.setPlanningTime(5.0);
    const auto deg = Param<std::vector<double>>(node, "start_joints_deg");
    start_.setToDefaultValues();
    std::vector<double> rad;
    for (double v : deg) rad.push_back(v * kDeg);
    start_.setJointGroupPositions(kGroup, rad);
    start_.update();
  }

  bool Plan(const std::string& name, double x, double y, const std::string& out_dir) {
    const double grasp_z = Param<double>(node_, "grasp_z");
    const geometry_msgs::msg::Pose grasp = Pose(x, y, grasp_z);
    const geometry_msgs::msg::Pose above = Pose(x, y, grasp_z + Param<double>(node_, "approach_height"));
    std::vector<Segment> segments(3);
    segments[0].name = "to_above";
    segments[1].name = "descend";
    segments[2].name = "lift";

    moveit::core::RobotState state(start_);
    // 시작 자세에 가장 가까운 관절 해를 목표로 써서 팔이 크게 뒤집히지 않게 한다
    moveit::core::RobotState goal(start_);
    if (!goal.setFromIK(model_->getJointModelGroup(kGroup), above, kTcp, 0.2)) {
      RCLCPP_ERROR(node_->get_logger(), "%s: 과일 위 자세의 역운동학 해가 없습니다", name.c_str());
      return false;
    }
    std::string planner = "PTP";
    if (!PlanJoint(state, goal, "pilz_industrial_motion_planner", "PTP", segments[0].trajectory)) {
      planner = "RRTConnect";
      if (!PlanJoint(state, goal, "ompl", "RRTConnectkConfigDefault", segments[0].trajectory)) {
        RCLCPP_ERROR(node_->get_logger(), "%s: 과일 위까지 충돌 없는 경로를 찾지 못했습니다", name.c_str());
        return false;
      }
    }
    Advance(state, segments[0].trajectory);
    if (!PlanLine(state, grasp, name, segments[1])) return false;
    if (!PlanLine(state, above, name, segments[2])) return false;
    Report(name, planner, segments, out_dir);
    return true;
  }

 private:
  geometry_msgs::msg::Pose Pose(double x, double y, double z) const {
    const auto rpy = Param<std::vector<double>>(node_, "grasp_rpy_deg");
    const Eigen::Quaterniond q = Eigen::AngleAxisd(rpy[2] * kDeg, Eigen::Vector3d::UnitZ()) *
                                 Eigen::AngleAxisd(rpy[1] * kDeg, Eigen::Vector3d::UnitY()) *
                                 Eigen::AngleAxisd(rpy[0] * kDeg, Eigen::Vector3d::UnitX());
    geometry_msgs::msg::Pose pose;
    pose.position.x = x;
    pose.position.y = y;
    pose.position.z = z;
    pose.orientation.x = q.x();
    pose.orientation.y = q.y();
    pose.orientation.z = q.z();
    pose.orientation.w = q.w();
    return pose;
  }

  bool PlanJoint(const moveit::core::RobotState& from, const moveit::core::RobotState& to,
                 const std::string& pipeline, const std::string& planner, moveit_msgs::msg::RobotTrajectory& out) {
    group_.setPlanningPipelineId(pipeline);
    group_.setPlannerId(planner);
    group_.setStartState(from);
    group_.setJointValueTarget(to);
    MoveGroupInterface::Plan plan;
    if (group_.plan(plan) != moveit::core::MoveItErrorCode::SUCCESS) return false;
    out = plan.trajectory_;
    return true;
  }

  // 직선 구간: 1 cm 간격이 아니라 2 mm 간격으로 풀고, 전 구간이 충돌 없이 풀릴 때만 받는다.
  bool PlanLine(moveit::core::RobotState& state, const geometry_msgs::msg::Pose& target, const std::string& fruit,
                Segment& segment) {
    group_.setStartState(state);
    moveit_msgs::msg::RobotTrajectory path;
    moveit_msgs::msg::MoveItErrorCodes code;
    const double fraction = group_.computeCartesianPath({target}, 0.002, 2.0, path, true, &code);
    if (fraction < 0.999) {
      RCLCPP_ERROR(node_->get_logger(), "%s: %s 직선 경로가 %.0f%% 까지만 풀립니다 (충돌 또는 관절 한계)",
                   fruit.c_str(), segment.name.c_str(), std::max(0.0, fraction) * 100.0);
      return false;
    }
    robot_trajectory::RobotTrajectory timed(model_, kGroup);
    timed.setRobotTrajectoryMsg(state, path);
    const double scale = Param<double>(node_, "velocity_scaling");
    if (!trajectory_processing::TimeOptimalTrajectoryGeneration().computeTimeStamps(timed, scale, scale)) return false;
    timed.getRobotTrajectoryMsg(segment.trajectory);
    Advance(state, segment.trajectory);
    return true;
  }

  void Advance(moveit::core::RobotState& state, const moveit_msgs::msg::RobotTrajectory& trajectory) const {
    const auto& joint = trajectory.joint_trajectory;
    state.setVariablePositions(joint.joint_names, joint.points.back().positions);
    state.update();
  }

  void Report(const std::string& name, const std::string& planner, const std::vector<Segment>& segments,
              const std::string& out_dir) const {
    std::filesystem::create_directories(out_dir);
    std::ofstream csv(out_dir + "/" + name + ".csv");
    csv << "segment,j1,j2,j3,j4,j5,j6,tcp_x,tcp_y,tcp_z\n";
    moveit::core::RobotState state(start_);
    for (const auto& segment : segments) {
      double min_z = 1e9, seconds = 0.0;
      std::map<std::string, double> first, last;
      const auto& joint = segment.trajectory.joint_trajectory;
      for (const auto& point : joint.points) {
        state.setVariablePositions(joint.joint_names, point.positions);
        state.update();
        const Eigen::Vector3d p = state.getGlobalLinkTransform(kTcp).translation();
        min_z = std::min(min_z, p.z());
        seconds = point.time_from_start.sec + point.time_from_start.nanosec * 1e-9;
        csv << segment.name;
        for (double v : point.positions) csv << ',' << v / kDeg;
        csv << ',' << p.x() * 1000 << ',' << p.y() * 1000 << ',' << p.z() * 1000 << '\n';
      }
      double max_turn = 0.0;
      for (size_t i = 0; i < joint.joint_names.size(); ++i)
        max_turn = std::max(max_turn, std::fabs(joint.points.back().positions[i] - joint.points.front().positions[i]));
      RCLCPP_INFO(node_->get_logger(), "%-12s %-8s %3zu점 %.1f초, TCP 최저 z %.1f mm, 관절 최대 변화 %.1f deg%s",
                  name.c_str(), segment.name.c_str(), joint.points.size(), seconds, min_z * 1000, max_turn / kDeg,
                  segment.name == "to_above" ? (" (" + planner + ")").c_str() : "");
    }
  }

  rclcpp::Node::SharedPtr node_;
  MoveGroupInterface group_;
  moveit::core::RobotModelConstPtr model_;
  moveit::core::RobotState start_;
};

int Run(const rclcpp::Node::SharedPtr& node) {
  if (!AddScene(node)) {
    RCLCPP_ERROR(node->get_logger(), "충돌 물체를 장면에 넣지 못했습니다");
    return 1;
  }
  const auto names = Param<std::vector<std::string>>(node, "fruit_names");
  const auto xy = Param<std::vector<double>>(node, "fruit_xy");
  const std::string wanted = node->get_parameter_or<std::string>("fruit", "all");
  const std::string out_dir = node->get_parameter_or<std::string>("out_dir", "plans");
  if (xy.size() != names.size() * 2) throw std::runtime_error("fruit_xy 는 과일마다 x, y 두 값이어야 합니다");
  PickPlanner planner(node);
  int tried = 0, ok = 0;
  for (size_t i = 0; i < names.size(); ++i) {
    if (wanted != "all" && wanted != names[i]) continue;
    ++tried;
    if (planner.Plan(names[i], xy[2 * i], xy[2 * i + 1], out_dir)) ++ok;
  }
  RCLCPP_INFO(node->get_logger(), "계획 성공 %d / %d (로봇은 움직이지 않음, 궤적: %s)", ok, tried, out_dir.c_str());
  return tried > 0 && ok == tried ? 0 : 1;
}

}  // namespace

int main(int argc, char** argv) {
  rclcpp::init(argc, argv);
  rclcpp::NodeOptions options;
  options.automatically_declare_parameters_from_overrides(true);
  auto node = rclcpp::Node::make_shared("plan_pick", options);
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node);
  std::thread spinner([&executor] { executor.spin(); });
  int rc = 1;
  try {
    rc = Run(node);
  } catch (const std::exception& e) {
    RCLCPP_ERROR(node->get_logger(), "%s", e.what());
  }
  executor.cancel();
  spinner.join();
  rclcpp::shutdown();
  return rc;
}
