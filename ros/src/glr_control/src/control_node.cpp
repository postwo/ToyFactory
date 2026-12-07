// 제어 골격 (1단계): /health/control 1Hz heartbeat + /emergency_stop 직접 구독.
// 비상 정지는 메인 서버가 멈춰 있어도 동작하도록 제어가 직접 받는다 (설계 원칙 7).
// 8단계에서 ExecuteSkill 액션 서버와 FR5 SDK 연결을 붙인다.
#include <chrono>
#include <memory>
#include <random>
#include <string>

#include "glr_interfaces/msg/health.hpp"
#include "rclcpp/rclcpp.hpp"
#include "std_msgs/msg/bool.hpp"

using namespace std::chrono_literals;

class ControlNode : public rclcpp::Node {
 public:
  ControlNode() : Node("control") {
    mock_ = declare_parameter<bool>("mock", false);
    std::random_device rd;
    instance_id_ = std::to_string(rd() % 0xffffff);
    pub_ = create_publisher<glr_interfaces::msg::Health>("/health/control", 10);
    // 래치(transient_local): 늦게 켜진 노드도 마지막 비상 정지 상태를 받는다.
    estop_sub_ = create_subscription<std_msgs::msg::Bool>(
        "/emergency_stop", rclcpp::QoS(1).reliable().transient_local(),
        [this](std_msgs::msg::Bool::SharedPtr m) {
          estop_ = m->data;
          RCLCPP_WARN(get_logger(), "비상 정지 %s", estop_ ? "걸림" : "해제");
        });
    timer_ = create_wall_timer(1s, [this]() { beat(); });
    RCLCPP_INFO(get_logger(), "control 시작 (mock=%d)", mock_);
  }

 private:
  void beat() {
    glr_interfaces::msg::Health h;
    h.stamp = now();
    h.node_name = "control";
    h.instance_id = instance_id_;
    h.status = estop_ ? glr_interfaces::msg::Health::STATUS_DEGRADED
                      : glr_interfaces::msg::Health::STATUS_OK;
    h.mock = mock_;
    h.detail = estop_ ? "emergency_stop" : "skeleton";
    pub_->publish(h);
  }

  bool mock_{false};
  bool estop_{false};
  std::string instance_id_;
  rclcpp::Publisher<glr_interfaces::msg::Health>::SharedPtr pub_;
  rclcpp::Subscription<std_msgs::msg::Bool>::SharedPtr estop_sub_;
  rclcpp::TimerBase::SharedPtr timer_;
};

int main(int argc, char** argv) {
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<ControlNode>());
  rclcpp::shutdown();
  return 0;
}
