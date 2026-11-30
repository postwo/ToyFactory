#include <algorithm>
#include <chrono>
#include <cmath>
#include <optional>

#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/bool.hpp>
#include <std_msgs/msg/string.hpp>
#include <geometry_msgs/msg/twist.hpp>
#include <nav_msgs/msg/odometry.hpp>

#include <limo_msgs/msg/line_error.hpp>
#include <limo_msgs/msg/station_marker.hpp>
#include <limo_msgs/msg/handover_event.hpp>
#include <limo_msgs/msg/suction_status.hpp>

#include "pause_gate.hpp"
#include "state_event_json.hpp"

using namespace std::chrono_literals;

// 아주 축소된 상태 머신: "신호를 받으면 출발지에서 도착지까지 라인을 따라 주행"만 한다.
// 계획안 부록 A의 StateEvent 등 전체 메시지 체계는 아직 연결하지 않았다.
// 출발 신호는 /handover_event(limo_msgs/HandoverEvent) — MediaPipe 적재 감지 노드가
// 박스를 LIMO에 올리는 전달 동작을 감지하면 HANDED_OVER를 보낸다(계획안 부록 A 그대로).
// 도킹 후 후진 신호는 /suction_status(limo_msgs/SuctionStatus) — 흡착 매니퓰레이터가
// 하역을 마치면(status=DONE) 후진을 시작한다. /start_drive(std_msgs/Bool)는 이제 수동
// 정지(false → IDLE) 용도로만 남아 있다.
// YOLO 기반 정지(사람/장애물)는 다음 단계다. /cmd_vel은 이 노드만 발행한다(계획안 원칙).
// 대시보드 알림: 출발(DRIVING)과 도착(ARRIVED)을 /state_event 로 보낸다. 주행 판단에는 쓰지 않는다.
// 작업자 정지: /operator_command 의 PAUSE 는 바로 속도 0 을 내고 상태·거리를 그대로 기억한다. RESUME 이면
// 멈춘 곳부터 이어 간다 (pause_gate.hpp). 네트워크를 거치므로 비상정지를 대신하지 않는다.
class StateMachineNode : public rclcpp::Node
{
public:
  StateMachineNode()
  : Node("limo_state_machine_node")
  {
    declare_parameter("base_linear_speed", 0.15);
    declare_parameter("steering_gain", 1.0);
    declare_parameter("steering_sign", -1.0);
    declare_parameter("max_angular_speed", 1.0);
    declare_parameter("target_marker_id", 4);
    declare_parameter("line_lost_timeout_sec", 1.0);
    declare_parameter("input_watchdog_sec", 1.0);
    declare_parameter("docking_distance_m", 0.08);
    declare_parameter("docking_marker_size_ratio", 0.4);
    // 실주행(2026-11-23): 테이프가 마커 앞에서 끝나 size_ratio 0.22 지점에서 라인을 잃고
    // 정지했다 — 라인이 아직 보일 때 접근 모드로 넘어가도록 0.25 → 0.18로 낮춘다.
    declare_parameter("docking_approach_size_ratio", 0.18);
    declare_parameter("docking_approach_linear_speed", 0.08);
    // 마커 기준 x(좌우 오프셋, m)/yaw(회전, rad)로 마커 중심에 정렬하며 접근한다.
    // station_node.cpp에 명시돼 있듯 이 축의 부호는 실측 검증된 적이 없다 — 실주행 중
    // 반대 방향으로 틀면 해당 sign 파라미터를 -1배 해서 뒤집는다.
    declare_parameter("docking_steering_gain_x", 2.0);
    declare_parameter("docking_steering_sign_x", 1.0);
    declare_parameter("docking_steering_gain_yaw", 0.6);
    // 실주행(2026-11-23): +1.0일 때 도착 yaw_error가 왕복마다 -0.037 → -0.042 → -0.074rad로
    // 커지며 우측으로 틀어졌다(양의 피드백). -1.0으로 뒤집자 -0.005/0.000/-0.005rad로 유지됐다.
    declare_parameter("docking_steering_sign_yaw", -1.0);
    declare_parameter("docking_max_angular_speed", 0.3);
    // station_node가 주는 yaw는 마커를 정면으로 볼 때 0이 아니라 ±π 근처다(실측 -3.13~-3.14).
    // 조향에는 (yaw - docking_yaw_offset_rad)를 -π~π로 감은 값을 쓴다 — 정면 정렬 시 0.
    declare_parameter("docking_yaw_offset_rad", M_PI);
    // 도킹 정지 후 출발 지점으로 후진 복귀한다. 출발(HANDED_OVER) 순간의 오도메트리 pose를
    // 저장해 두고, 현재 위치를 출발 방향축에 투영한 전후 거리가 0이 될 때까지 후진한다.
    // 실주행(2026-11-23): 명령 속도 적분 방식은 전진 경로(우측 출발 → 레인 중앙으로 S자)가
    // 후진 직선보다 길고 저속 접근/급정지 차이까지 겹쳐 왕복마다 ~1.5cm씩 더 후진했다.
    // 토픽은 EKF 출력(/odometry/filtered)을 쓴다 — 원시 /odom(바퀴만)은 스키드 스티어라
    // yaw가 3회 왕복에 34° 틀어졌고, filtered는 yaw≈0, 위치 오차 ~7mm였다.
    declare_parameter("reverse_linear_speed", 0.15);
    declare_parameter("odom_topic", "/odometry/filtered");
    declare_parameter("odom_timeout_sec", 0.5);
    // 남은 거리가 이 값 이하로 줄면 속도를 비례해서 줄인다(급정지 관성 밀림 완화).
    declare_parameter("reverse_slowdown_distance_m", 0.10);
    declare_parameter("reverse_min_linear_speed", 0.04);
    declare_parameter("reverse_stop_tolerance_m", 0.005);
    // 안전장치: 오도메트리 모드에서도 명령 적분 거리가 전진 거리 + 이 값을 넘으면 멈춘다.
    declare_parameter("reverse_max_overshoot_m", 0.10);

    base_linear_speed_ = get_parameter("base_linear_speed").as_double();
    steering_gain_ = get_parameter("steering_gain").as_double();
    steering_sign_ = get_parameter("steering_sign").as_double();
    max_angular_speed_ = get_parameter("max_angular_speed").as_double();
    target_marker_id_ = static_cast<int8_t>(get_parameter("target_marker_id").as_int());
    line_lost_timeout_sec_ = get_parameter("line_lost_timeout_sec").as_double();
    input_watchdog_sec_ = get_parameter("input_watchdog_sec").as_double();
    docking_distance_m_ = get_parameter("docking_distance_m").as_double();
    docking_marker_size_ratio_ = get_parameter("docking_marker_size_ratio").as_double();
    docking_approach_size_ratio_ = get_parameter("docking_approach_size_ratio").as_double();
    docking_approach_linear_speed_ = get_parameter("docking_approach_linear_speed").as_double();
    docking_steering_gain_x_ = get_parameter("docking_steering_gain_x").as_double();
    docking_steering_sign_x_ = get_parameter("docking_steering_sign_x").as_double();
    docking_steering_gain_yaw_ = get_parameter("docking_steering_gain_yaw").as_double();
    docking_steering_sign_yaw_ = get_parameter("docking_steering_sign_yaw").as_double();
    docking_max_angular_speed_ = get_parameter("docking_max_angular_speed").as_double();
    docking_yaw_offset_rad_ = get_parameter("docking_yaw_offset_rad").as_double();
    reverse_linear_speed_ = get_parameter("reverse_linear_speed").as_double();
    odom_timeout_sec_ = get_parameter("odom_timeout_sec").as_double();
    reverse_slowdown_distance_m_ = get_parameter("reverse_slowdown_distance_m").as_double();
    reverse_min_linear_speed_ = get_parameter("reverse_min_linear_speed").as_double();
    reverse_stop_tolerance_m_ = get_parameter("reverse_stop_tolerance_m").as_double();
    reverse_max_overshoot_m_ = get_parameter("reverse_max_overshoot_m").as_double();

    cmd_vel_pub_ = create_publisher<geometry_msgs::msg::Twist>("/cmd_vel", rclcpp::QoS(1));
    state_event_pub_ = create_publisher<std_msgs::msg::String>("/state_event", rclcpp::QoS(10));

    rclcpp::QoS best_effort_qos(1);
    best_effort_qos.best_effort();

    line_error_sub_ = create_subscription<limo_msgs::msg::LineError>(
      "/line_error", best_effort_qos,
      std::bind(&StateMachineNode::line_error_callback, this, std::placeholders::_1));

    station_sub_ = create_subscription<limo_msgs::msg::StationMarker>(
      "/station", best_effort_qos,
      std::bind(&StateMachineNode::station_callback, this, std::placeholders::_1));

    handover_event_sub_ = create_subscription<limo_msgs::msg::HandoverEvent>(
      "/handover_event", rclcpp::QoS(10),
      std::bind(&StateMachineNode::handover_event_callback, this, std::placeholders::_1));

    suction_status_sub_ = create_subscription<limo_msgs::msg::SuctionStatus>(
      "/suction_status", best_effort_qos,
      std::bind(&StateMachineNode::suction_status_callback, this, std::placeholders::_1));

    odom_sub_ = create_subscription<nav_msgs::msg::Odometry>(
      get_parameter("odom_topic").as_string(), rclcpp::QoS(10),
      std::bind(&StateMachineNode::odom_callback, this, std::placeholders::_1));

    start_drive_sub_ = create_subscription<std_msgs::msg::Bool>(
      "/start_drive", rclcpp::QoS(10),
      std::bind(&StateMachineNode::start_drive_callback, this, std::placeholders::_1));

    operator_command_sub_ = create_subscription<std_msgs::msg::String>(
      "/operator_command", rclcpp::QoS(10),
      std::bind(&StateMachineNode::operator_command_callback, this, std::placeholders::_1));

    // 계획안 부록 A: /cmd_vel은 상태 머신이 20Hz로 발행한다.
    timer_ = create_wall_timer(50ms, std::bind(&StateMachineNode::control_loop, this));

    RCLCPP_INFO(get_logger(), "limo_state_machine_node ready, state=IDLE");
  }

private:
  void publish_state_event(const std::string & data)
  {
    std_msgs::msg::String msg;
    msg.data = data;
    state_event_pub_->publish(msg);
  }

  void announce(limo_state_machine::Announce what)
  {
    if (what == limo_state_machine::Announce::PAUSED) {
      publish_state_event(limo_state_machine::state_event_json("OPERATOR_PAUSE"));
    } else if (what == limo_state_machine::Announce::RESUMED) {
      publish_state_event(limo_state_machine::state_event_json("OPERATOR_RESUME"));
    }
  }

  bool line_error_fresh()
  {
    return have_line_error_ && (now() - last_line_error_time_).seconds() <= input_watchdog_sec_;
  }

  void operator_command_callback(const std_msgs::msg::String::ConstSharedPtr msg)
  {
    const bool moving = state_ == State::DRIVING || state_ == State::REVERSING;
    if (msg->data == "PAUSE") {
      const auto what = pause_gate_.pause(state_ != State::IDLE, moving);
      if (pause_gate_.held()) {
        cmd_vel_pub_->publish(geometry_msgs::msg::Twist());  // 다음 주기를 기다리지 않고 바로 멈춘다
        RCLCPP_INFO(get_logger(), "작업자 정지");
      }
      announce(what);
    } else if (msg->data == "RESUME" && pause_gate_.held()) {
      // 눈(라인)이나 위치(odom) 입력이 없는 채로 이어 가면 바로 IDLE 로 떨어져 멈춘 곳을 잃는다.
      const bool ready =
        state_ == State::DRIVING ? line_error_fresh() :
        state_ == State::REVERSING ? (!reverse_use_odom_ || odom_fresh()) : true;
      announce(pause_gate_.resume(ready));
      if (ready) {
        line_lost_since_.reset();  // 멈춰 있던 시간은 라인 유실 시간에 넣지 않는다
        RCLCPP_INFO(get_logger(), "작업자 재개");
      } else {
        RCLCPP_WARN(get_logger(), "재개 보류 — 주행 입력(line_error 또는 odom)이 끊겨 있음");
      }
    }
  }

  void line_error_callback(const limo_msgs::msg::LineError::ConstSharedPtr msg)
  {
    last_line_error_ = *msg;
    have_line_error_ = true;
    last_line_error_time_ = now();
  }

  void station_callback(const limo_msgs::msg::StationMarker::ConstSharedPtr msg)
  {
    last_station_ = *msg;
    have_station_ = true;
  }

  void odom_callback(const nav_msgs::msg::Odometry::ConstSharedPtr msg)
  {
    const auto & q = msg->pose.pose.orientation;
    last_odom_ = Pose2D{
      msg->pose.pose.position.x,
      msg->pose.pose.position.y,
      std::atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))};
    last_odom_time_ = now();
    have_odom_ = true;
  }

  bool odom_fresh()
  {
    return have_odom_ && (now() - last_odom_time_).seconds() <= odom_timeout_sec_;
  }

  // 출발 pose 기준, 현재 위치를 출발 방향축에 투영한 전진 거리(m). 출발점보다 뒤면 음수.
  double odom_progress_from_start() const
  {
    return (last_odom_.x - start_pose_->x) * std::cos(start_pose_->yaw) +
           (last_odom_.y - start_pose_->y) * std::sin(start_pose_->yaw);
  }

  void handover_event_callback(const limo_msgs::msg::HandoverEvent::ConstSharedPtr msg)
  {
    // MediaPipe 적재 감지 노드가 보내는 전달 완료/취소 이벤트. HANDED_OVER만 출발을 트리거하고,
    // CANCELLED(빈손·구역 밖·시간 초과 등)는 무시한다 — 계획안 "전달 감지 규칙".
    // IDLE이 아닐 때 들어온 HANDED_OVER(이미 주행 중 등)도 무시한다.
    if (msg->event == limo_msgs::msg::HandoverEvent::HANDED_OVER && state_ == State::IDLE) {
      state_ = State::DRIVING;
      traveled_distance_m_ = 0.0;
      publish_state_event(limo_state_machine::state_event_json("DRIVING"));
      if (odom_fresh()) {
        start_pose_ = last_odom_;
        RCLCPP_INFO(
          get_logger(), "handover_event(HANDED_OVER) 수신, state=DRIVING (출발 odom x=%.3f y=%.3f yaw=%.3f)",
          start_pose_->x, start_pose_->y, start_pose_->yaw);
      } else {
        start_pose_.reset();
        RCLCPP_WARN(
          get_logger(), "handover_event(HANDED_OVER) 수신, state=DRIVING — odom 없음, 후진은 명령 적분 방식");
      }
    }
  }

  void suction_status_callback(const limo_msgs::msg::SuctionStatus::ConstSharedPtr msg)
  {
    // 흡착 매니퓰레이터가 하역을 마치면(status=DONE) DOCKED 상태를 벗어나 후진을 시작한다.
    // 5Hz로 계속 발행되는 상태값이라 "전환 감지"가 아니라 DOCKED일 때 들어온 DONE에 그대로
    // 반응한다 — DOCKED를 벗어난 뒤(REVERSING 등)에는 상태 가드로 재트리거를 막는다.
    if (msg->status == limo_msgs::msg::SuctionStatus::DONE && state_ == State::DOCKED) {
      state_ = State::REVERSING;
      reversed_distance_m_ = 0.0;
      announce(pause_gate_.wants_to_move());
      reverse_use_odom_ = start_pose_.has_value() && odom_fresh();
      if (reverse_use_odom_) {
        RCLCPP_INFO(
          get_logger(), "suction_status(DONE) 수신, state=REVERSING (odom 기준 남은 거리 %.3fm, 명령 적분 %.3fm)",
          odom_progress_from_start(), traveled_distance_m_);
      } else {
        RCLCPP_WARN(
          get_logger(), "suction_status(DONE) 수신, state=REVERSING (odom 없음 — 명령 적분 %.3fm만큼 후진)",
          traveled_distance_m_);
      }
    }
  }

  void start_drive_callback(const std_msgs::msg::Bool::ConstSharedPtr msg)
  {
    // 출발(/handover_event)과 후진(/suction_status)이 각각 전담 토픽으로 옮겨갔으니,
    // 이 토픽은 이제 수동 정지 훅으로만 쓴다: false를 받으면 바로 IDLE로 멈춘다.
    if (!msg->data && state_ != State::IDLE) {
      state_ = State::IDLE;
      pause_gate_.clear();
      RCLCPP_INFO(get_logger(), "stop signal received, state=IDLE");
    }
  }

  // 목표 마커가 지금 보이는지(크기 조건 없이).
  bool target_marker_visible() const
  {
    return have_station_ && last_station_.found &&
           last_station_.marker_id == target_marker_id_ &&
           !std::isnan(last_station_.x) && !std::isnan(last_station_.yaw);
  }

  // 마커 정면 기준 yaw 오차(-π~π). 정면 정렬 시 0.
  double marker_yaw_error() const
  {
    const double yaw_raw = last_station_.yaw - docking_yaw_offset_rad_;
    return std::atan2(std::sin(yaw_raw), std::cos(yaw_raw));
  }

  // ArUco로 마커 중심에 정렬하며 저속 접근(비주얼 서보잉). x(좌우 오프셋)와
  // yaw 오차(정면 기준으로 감은 값)를 0으로 줄이는 방향으로 조향한다.
  geometry_msgs::msg::Twist marker_servo_cmd() const
  {
    const double yaw_error = marker_yaw_error();
    double angular =
      docking_steering_sign_x_ * docking_steering_gain_x_ * last_station_.x +
      docking_steering_sign_yaw_ * docking_steering_gain_yaw_ * yaw_error;
    angular = std::clamp(angular, -docking_max_angular_speed_, docking_max_angular_speed_);
    geometry_msgs::msg::Twist cmd;
    cmd.linear.x = docking_approach_linear_speed_;
    cmd.angular.z = angular;
    return cmd;
  }

  void control_loop()
  {
    // timer가 50ms 주기로 돌므로, 이동 거리 적분에도 같은 값을 쓴다.
    constexpr double kDtSec = 0.05;

    // 시작 상태는 정지. 정지 조건은 항상 마지막에 덮어써서 주행 명령을 이긴다.
    geometry_msgs::msg::Twist cmd;  // 기본값: 정지(0,0)

    // 작업자 정지: 속도 0 만 내고 판정·거리 적산을 모두 쉰다.
    if (pause_gate_.held()) {
      cmd_vel_pub_->publish(cmd);
      return;
    }

    if (state_ == State::REVERSING) {
      // 후진 중에는 line_error/station을 보지 않고 직진만 한다 — 카메라가 전방을 보므로
      // 후진 경로를 시각적으로 교정할 입력이 없다.
      cmd.angular.z = 0.0;
      if (reverse_use_odom_) {
        const double remaining = odom_progress_from_start();
        if (!odom_fresh()) {
          RCLCPP_WARN(get_logger(), "후진 중 odom 끊김 — 정지(남은 거리 %.3fm)", remaining);
          state_ = State::IDLE;
        } else if (remaining <= reverse_stop_tolerance_m_) {
          RCLCPP_INFO(
            get_logger(), "후진 완료(odom 기준 출발점 대비 %.3fm, 명령 적분 %.3fm) — 정지",
            remaining, reversed_distance_m_);
          state_ = State::IDLE;
        } else if (reversed_distance_m_ >= traveled_distance_m_ + reverse_max_overshoot_m_) {
          RCLCPP_WARN(
            get_logger(), "후진 명령 적분 %.3fm가 안전 한도 초과 — 정지(odom 남은 거리 %.3fm)",
            reversed_distance_m_, remaining);
          state_ = State::IDLE;
        } else {
          double speed = reverse_linear_speed_;
          if (remaining < reverse_slowdown_distance_m_) {
            speed = std::max(
              reverse_min_linear_speed_,
              reverse_linear_speed_ * remaining / reverse_slowdown_distance_m_);
          }
          cmd.linear.x = -speed;
          reversed_distance_m_ += speed * kDtSec;
        }
      } else {
        // 폴백: odom이 없으면 기존처럼 명령 속도 적분 거리(traveled_distance_m_)만큼 후진.
        cmd.linear.x = -reverse_linear_speed_;
        reversed_distance_m_ += reverse_linear_speed_ * kDtSec;
        if (reversed_distance_m_ >= traveled_distance_m_) {
          RCLCPP_INFO(
            get_logger(), "후진 완료(명령 적분 %.3fm) — 정지", reversed_distance_m_);
          state_ = State::IDLE;
        }
      }
      if (state_ == State::IDLE) {
        cmd = geometry_msgs::msg::Twist();
      }
    } else if (state_ == State::DRIVING) {
      const bool line_stale =
        !have_line_error_ ||
        (now() - last_line_error_time_).seconds() > input_watchdog_sec_;

      // 마커가 이미 화면의 docking_approach_size_ratio_ 이상을 차지할 만큼 가까워지면,
      // line_error는 더 이상 믿지 않는다 — line_tracer의 ROI는 화면 하단 고정 영역이라
      // 마커의 검은 면이 접근 중 그 영역을 스치며 테이프로 오인되어 급격히 틀어지는
      // 사고가 실제로 관측됐다(마커 근접 시에만 반복되는 우회전). 이 구간에서는 조향을
      // 끄고 저속 직진만 하다가, 기존 도착 판정(아래)이 정지시킨다.
      const bool approaching_marker =
        target_marker_visible() &&
        !std::isnan(last_station_.size_ratio) &&
        last_station_.size_ratio >= docking_approach_size_ratio_;

      if (line_stale) {
        RCLCPP_WARN_THROTTLE(
          get_logger(), *get_clock(), 1000,
          "line_error 입력 끊김 — 정지");
        state_ = State::IDLE;
      } else if (approaching_marker) {
        // 마커 근접 구간: line_error는 쓰지 않고 마커 정렬 접근만 한다.
        cmd = marker_servo_cmd();
        line_lost_since_.reset();
      } else if (last_line_error_.found) {
        const double error = last_line_error_.error;
        double angular = steering_sign_ * steering_gain_ * error;
        angular = std::clamp(angular, -max_angular_speed_, max_angular_speed_);
        cmd.linear.x = base_linear_speed_;
        cmd.angular.z = angular;
      } else if (target_marker_visible()) {
        // 라인은 놓쳤지만 목표 마커가 보이면(테이프가 마커 앞에서 끊긴 경우 등) 정지하지 않고
        // 마커 정렬 접근을 이어간다 — 도착 판정(아래)이 정지시킨다.
        cmd = marker_servo_cmd();
        line_lost_since_.reset();
      } else {
        // 라인을 잠깐 놓쳤을 때: 직전 방향으로 저속 직진. 오래 놓치면(fail_ratio 반영은
        // 추후 단계) line_lost_timeout_sec_만큼 지나면 정지한다. 지금은 found=false가
        // 들어온 시점부터 잰다 — 코너·탐색 같은 단계적 대응은 다음 단계 과제.
        if (!line_lost_since_.has_value()) {
          line_lost_since_ = now();
        }
        if ((now() - *line_lost_since_).seconds() > line_lost_timeout_sec_) {
          RCLCPP_WARN_THROTTLE(
            get_logger(), *get_clock(), 1000,
            "라인을 %.1f초 넘게 못 찾음 — 정지", line_lost_timeout_sec_);
          state_ = State::IDLE;
        } else {
          cmd.linear.x = base_linear_speed_ * 0.5;
          cmd.angular.z = 0.0;
        }
      }

      if (last_line_error_.found) {
        line_lost_since_.reset();
      }

      // 이번 tick에 실제로 명령한 전진 속도를 적산 — 도착 후 같은 거리만큼 후진하는 데 쓴다.
      traveled_distance_m_ += cmd.linear.x * kDtSec;

      // 도착 판정 — 항상 마지막에 확인해서 주행 명령을 덮어쓴다.
      // 마커는 트랙이 짧으면 출발선에서부터 보이므로, ID 일치만으로는 도착 판정이 안 된다.
      // solvePnP 기반 거리(y)는 근접 거리에서 부정확해서 실주행 중 8cm 임계값이 전혀
      // 트리거되지 않고 마커와 충돌한 사례가 있었다 — 화면 내 마커 크기 비율(size_ratio,
      // 캘리브레이션 영향을 받지 않음)이 docking_marker_size_ratio_ 이상이 되거나,
      // 거리(y)가 docking_distance_m_ 이내가 되면(둘 중 하나) 도착으로 본다.
      const bool size_close =
        have_station_ && last_station_.found &&
        !std::isnan(last_station_.size_ratio) &&
        last_station_.size_ratio >= docking_marker_size_ratio_;
      const bool distance_close =
        have_station_ && last_station_.found &&
        std::abs(last_station_.y) <= docking_distance_m_;

      if (have_station_ && last_station_.found && last_station_.marker_id == target_marker_id_ &&
        (size_close || distance_close))
      {
        RCLCPP_INFO(
          get_logger(),
          "도착 마커(id=%d, 거리=%.3fm, size_ratio=%.2f, x=%.3fm, yaw_error=%.3frad) 인식 — 정지, "
          "후진은 /suction_status(DONE) 대기(%.3fm)",
          target_marker_id_, last_station_.y, last_station_.size_ratio,
          last_station_.x, marker_yaw_error(), traveled_distance_m_);
        state_ = State::DOCKED;
        cmd = geometry_msgs::msg::Twist();
        // 정지 오차는 마커 기준 좌우 어긋남이다. 마커까지의 거리(y)는 일부러 두는 간격이라 오차가 아니다.
        publish_state_event(
          limo_state_machine::state_event_json("ARRIVED", std::abs(last_station_.x)));
      }
    }

    if (state_ == State::IDLE || state_ == State::DOCKED) {
      cmd = geometry_msgs::msg::Twist();
      line_lost_since_.reset();
    }

    cmd_vel_pub_->publish(cmd);
  }

  double base_linear_speed_;
  double steering_gain_;
  double steering_sign_;
  double max_angular_speed_;
  int8_t target_marker_id_;
  double line_lost_timeout_sec_;
  double input_watchdog_sec_;
  double docking_distance_m_;
  double docking_marker_size_ratio_;
  double docking_approach_size_ratio_;
  double docking_approach_linear_speed_;
  double docking_steering_gain_x_;
  double docking_steering_sign_x_;
  double docking_steering_gain_yaw_;
  double docking_steering_sign_yaw_;
  double docking_max_angular_speed_;
  double docking_yaw_offset_rad_;
  double reverse_linear_speed_;
  double odom_timeout_sec_;
  double reverse_slowdown_distance_m_;
  double reverse_min_linear_speed_;
  double reverse_stop_tolerance_m_;
  double reverse_max_overshoot_m_;

  struct Pose2D
  {
    double x = 0.0;
    double y = 0.0;
    double yaw = 0.0;
  };
  bool have_odom_ = false;
  Pose2D last_odom_;
  rclcpp::Time last_odom_time_;
  std::optional<Pose2D> start_pose_;
  bool reverse_use_odom_ = false;

  enum class State { IDLE, DRIVING, DOCKED, REVERSING };
  State state_ = State::IDLE;
  limo_state_machine::PauseGate pause_gate_;
  double traveled_distance_m_ = 0.0;
  double reversed_distance_m_ = 0.0;

  bool have_line_error_ = false;
  bool have_station_ = false;
  limo_msgs::msg::LineError last_line_error_;
  limo_msgs::msg::StationMarker last_station_;
  rclcpp::Time last_line_error_time_;
  std::optional<rclcpp::Time> line_lost_since_;

  rclcpp::Publisher<geometry_msgs::msg::Twist>::SharedPtr cmd_vel_pub_;
  rclcpp::Publisher<std_msgs::msg::String>::SharedPtr state_event_pub_;
  rclcpp::Subscription<limo_msgs::msg::LineError>::SharedPtr line_error_sub_;
  rclcpp::Subscription<limo_msgs::msg::StationMarker>::SharedPtr station_sub_;
  rclcpp::Subscription<limo_msgs::msg::HandoverEvent>::SharedPtr handover_event_sub_;
  rclcpp::Subscription<limo_msgs::msg::SuctionStatus>::SharedPtr suction_status_sub_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr odom_sub_;
  rclcpp::Subscription<std_msgs::msg::Bool>::SharedPtr start_drive_sub_;
  rclcpp::Subscription<std_msgs::msg::String>::SharedPtr operator_command_sub_;
  rclcpp::TimerBase::SharedPtr timer_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<StateMachineNode>());
  rclcpp::shutdown();
  return 0;
}
