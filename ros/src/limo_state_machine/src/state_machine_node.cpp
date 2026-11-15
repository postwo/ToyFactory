#include <algorithm>
#include <chrono>
#include <cmath>
#include <optional>

#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/bool.hpp>
#include <geometry_msgs/msg/twist.hpp>

#include <limo_msgs/msg/line_error.hpp>
#include <limo_msgs/msg/station_marker.hpp>

using namespace std::chrono_literals;

// 아주 축소된 상태 머신: "신호를 받으면 출발지에서 도착지까지 라인을 따라 주행"만 한다.
// 계획안 부록 A의 HandAction/StateEvent 등 전체 메시지 체계는 아직 연결하지 않았다 —
// 지금은 시작 신호를 /start_drive(std_msgs/Bool)로 단순화했고, 상태 전이 로깅(/state_event)과
// YOLO 기반 정지(사람/정지 표지판)는 다음 단계다. /cmd_vel은 이 노드만 발행한다(계획안 원칙).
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

    base_linear_speed_ = get_parameter("base_linear_speed").as_double();
    steering_gain_ = get_parameter("steering_gain").as_double();
    steering_sign_ = get_parameter("steering_sign").as_double();
    max_angular_speed_ = get_parameter("max_angular_speed").as_double();
    target_marker_id_ = static_cast<int8_t>(get_parameter("target_marker_id").as_int());
    line_lost_timeout_sec_ = get_parameter("line_lost_timeout_sec").as_double();
    input_watchdog_sec_ = get_parameter("input_watchdog_sec").as_double();

    cmd_vel_pub_ = create_publisher<geometry_msgs::msg::Twist>("/cmd_vel", rclcpp::QoS(1));

    rclcpp::QoS best_effort_qos(1);
    best_effort_qos.best_effort();

    line_error_sub_ = create_subscription<limo_msgs::msg::LineError>(
      "/line_error", best_effort_qos,
      std::bind(&StateMachineNode::line_error_callback, this, std::placeholders::_1));

    station_sub_ = create_subscription<limo_msgs::msg::StationMarker>(
      "/station", best_effort_qos,
      std::bind(&StateMachineNode::station_callback, this, std::placeholders::_1));

    start_drive_sub_ = create_subscription<std_msgs::msg::Bool>(
      "/start_drive", rclcpp::QoS(10),
      std::bind(&StateMachineNode::start_drive_callback, this, std::placeholders::_1));

    // 계획안 부록 A: /cmd_vel은 상태 머신이 20Hz로 발행한다.
    timer_ = create_wall_timer(50ms, std::bind(&StateMachineNode::control_loop, this));

    RCLCPP_INFO(get_logger(), "limo_state_machine_node ready, state=IDLE");
  }

private:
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

  void start_drive_callback(const std_msgs::msg::Bool::ConstSharedPtr msg)
  {
    if (msg->data && !driving_) {
      driving_ = true;
      RCLCPP_INFO(get_logger(), "start signal received, state=DRIVING");
    } else if (!msg->data && driving_) {
      driving_ = false;
      RCLCPP_INFO(get_logger(), "stop signal received, state=IDLE");
    }
  }

  void control_loop()
  {
    // 시작 상태는 정지. 정지 조건은 항상 마지막에 덮어써서 주행 명령을 이긴다.
    geometry_msgs::msg::Twist cmd;  // 기본값: 정지(0,0)

    if (driving_) {
      const bool line_stale =
        !have_line_error_ ||
        (now() - last_line_error_time_).seconds() > input_watchdog_sec_;

      if (line_stale) {
        RCLCPP_WARN_THROTTLE(
          get_logger(), *get_clock(), 1000,
          "line_error 입력 끊김 — 정지");
        driving_ = false;
      } else if (last_line_error_.found) {
        const double error = last_line_error_.error;
        double angular = steering_sign_ * steering_gain_ * error;
        angular = std::clamp(angular, -max_angular_speed_, max_angular_speed_);
        cmd.linear.x = base_linear_speed_;
        cmd.angular.z = angular;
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
          driving_ = false;
        } else {
          cmd.linear.x = base_linear_speed_ * 0.5;
          cmd.angular.z = 0.0;
        }
      }

      if (last_line_error_.found) {
        line_lost_since_.reset();
      }

      // 도착 판정 — 항상 마지막에 확인해서 주행 명령을 덮어쓴다.
      if (have_station_ && last_station_.found && last_station_.marker_id == target_marker_id_) {
        RCLCPP_INFO(get_logger(), "도착 마커(id=%d) 인식 — 정지", target_marker_id_);
        driving_ = false;
        cmd = geometry_msgs::msg::Twist();
      }
    }

    if (!driving_) {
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

  bool driving_ = false;
  bool have_line_error_ = false;
  bool have_station_ = false;
  limo_msgs::msg::LineError last_line_error_;
  limo_msgs::msg::StationMarker last_station_;
  rclcpp::Time last_line_error_time_;
  std::optional<rclcpp::Time> line_lost_since_;

  rclcpp::Publisher<geometry_msgs::msg::Twist>::SharedPtr cmd_vel_pub_;
  rclcpp::Subscription<limo_msgs::msg::LineError>::SharedPtr line_error_sub_;
  rclcpp::Subscription<limo_msgs::msg::StationMarker>::SharedPtr station_sub_;
  rclcpp::Subscription<std_msgs::msg::Bool>::SharedPtr start_drive_sub_;
  rclcpp::TimerBase::SharedPtr timer_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<StateMachineNode>());
  rclcpp::shutdown();
  return 0;
}
