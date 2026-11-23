#include <algorithm>
#include <chrono>
#include <cmath>
#include <optional>

#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/bool.hpp>
#include <geometry_msgs/msg/twist.hpp>

#include <limo_msgs/msg/line_error.hpp>
#include <limo_msgs/msg/station_marker.hpp>
#include <limo_msgs/msg/handover_event.hpp>
#include <limo_msgs/msg/suction_status.hpp>

using namespace std::chrono_literals;

// 아주 축소된 상태 머신: "신호를 받으면 출발지에서 도착지까지 라인을 따라 주행"만 한다.
// 계획안 부록 A의 StateEvent 등 전체 메시지 체계는 아직 연결하지 않았다.
// 출발 신호는 /handover_event(limo_msgs/HandoverEvent) — MediaPipe 적재 감지 노드가
// 박스를 LIMO에 올리는 전달 동작을 감지하면 HANDED_OVER를 보낸다(계획안 부록 A 그대로).
// 도킹 후 후진 신호는 /suction_status(limo_msgs/SuctionStatus) — 흡착 매니퓰레이터가
// 하역을 마치면(status=DONE) 후진을 시작한다. /start_drive(std_msgs/Bool)는 이제 수동
// 정지(false → IDLE) 용도로만 남아 있다.
// YOLO 기반 정지(사람/장애물)는 다음 단계다. /cmd_vel은 이 노드만 발행한다(계획안 원칙).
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
    declare_parameter("docking_steering_sign_yaw", 1.0);
    declare_parameter("docking_max_angular_speed", 0.3);
    // station_node가 주는 yaw는 마커를 정면으로 볼 때 0이 아니라 ±π 근처다(실측 -3.13~-3.14).
    // 조향에는 (yaw - docking_yaw_offset_rad)를 -π~π로 감은 값을 쓴다 — 정면 정렬 시 0.
    declare_parameter("docking_yaw_offset_rad", M_PI);
    // 도킹 정지 후 전진한 만큼 그대로 후진해서 복귀한다. 오도메트리를 쓰지 않고
    // 이 노드가 직접 발행한 cmd.linear.x를 매 control_loop(50ms)마다 적분해 이동 거리를
    // 추정한다(바퀴 슬립 등으로 실제 거리와는 오차가 있을 수 있음 — 추후 /odom 연결 시 교체).
    declare_parameter("reverse_linear_speed", 0.15);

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

    cmd_vel_pub_ = create_publisher<geometry_msgs::msg::Twist>("/cmd_vel", rclcpp::QoS(1));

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

  void handover_event_callback(const limo_msgs::msg::HandoverEvent::ConstSharedPtr msg)
  {
    // MediaPipe 적재 감지 노드가 보내는 전달 완료/취소 이벤트. HANDED_OVER만 출발을 트리거하고,
    // CANCELLED(빈손·구역 밖·시간 초과 등)는 무시한다 — 계획안 "전달 감지 규칙".
    // IDLE이 아닐 때 들어온 HANDED_OVER(이미 주행 중 등)도 무시한다.
    if (msg->event == limo_msgs::msg::HandoverEvent::HANDED_OVER && state_ == State::IDLE) {
      state_ = State::DRIVING;
      traveled_distance_m_ = 0.0;
      RCLCPP_INFO(get_logger(), "handover_event(HANDED_OVER) 수신, state=DRIVING");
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
      RCLCPP_INFO(
        get_logger(), "suction_status(DONE) 수신, state=REVERSING (목표 %.3fm)",
        traveled_distance_m_);
    }
  }

  void start_drive_callback(const std_msgs::msg::Bool::ConstSharedPtr msg)
  {
    // 출발(/handover_event)과 후진(/suction_status)이 각각 전담 토픽으로 옮겨갔으니,
    // 이 토픽은 이제 수동 정지 훅으로만 쓴다: false를 받으면 바로 IDLE로 멈춘다.
    if (!msg->data && state_ != State::IDLE) {
      state_ = State::IDLE;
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

  // ArUco로 마커 중심에 정렬하며 저속 접근(비주얼 서보잉). x(좌우 오프셋)와
  // yaw 오차(정면 기준으로 감은 값)를 0으로 줄이는 방향으로 조향한다.
  geometry_msgs::msg::Twist marker_servo_cmd() const
  {
    const double yaw_raw = last_station_.yaw - docking_yaw_offset_rad_;
    const double yaw_error = std::atan2(std::sin(yaw_raw), std::cos(yaw_raw));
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

    if (state_ == State::REVERSING) {
      // 도킹 지점에서 전진한 거리(traveled_distance_m_)만큼 후진한다. 후진 중에는
      // line_error/station을 보지 않고 직진만 한다 — 카메라가 전방을 보므로 후진 경로를
      // 시각적으로 교정할 입력이 없다.
      cmd.linear.x = -reverse_linear_speed_;
      cmd.angular.z = 0.0;
      reversed_distance_m_ += reverse_linear_speed_ * kDtSec;

      if (reversed_distance_m_ >= traveled_distance_m_) {
        RCLCPP_INFO(
          get_logger(), "후진 완료(%.3fm) — 정지", reversed_distance_m_);
        state_ = State::IDLE;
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
          "도착 마커(id=%d, 거리=%.3fm, size_ratio=%.2f) 인식 — 정지, "
          "후진은 /suction_status(DONE) 대기(%.3fm)",
          target_marker_id_, last_station_.y, last_station_.size_ratio, traveled_distance_m_);
        state_ = State::DOCKED;
        cmd = geometry_msgs::msg::Twist();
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

  enum class State { IDLE, DRIVING, DOCKED, REVERSING };
  State state_ = State::IDLE;
  double traveled_distance_m_ = 0.0;
  double reversed_distance_m_ = 0.0;

  bool have_line_error_ = false;
  bool have_station_ = false;
  limo_msgs::msg::LineError last_line_error_;
  limo_msgs::msg::StationMarker last_station_;
  rclcpp::Time last_line_error_time_;
  std::optional<rclcpp::Time> line_lost_since_;

  rclcpp::Publisher<geometry_msgs::msg::Twist>::SharedPtr cmd_vel_pub_;
  rclcpp::Subscription<limo_msgs::msg::LineError>::SharedPtr line_error_sub_;
  rclcpp::Subscription<limo_msgs::msg::StationMarker>::SharedPtr station_sub_;
  rclcpp::Subscription<limo_msgs::msg::HandoverEvent>::SharedPtr handover_event_sub_;
  rclcpp::Subscription<limo_msgs::msg::SuctionStatus>::SharedPtr suction_status_sub_;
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
