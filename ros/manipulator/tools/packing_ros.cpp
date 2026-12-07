#include "packing_ros.hpp"

#include <iostream>

// TOYFACTORY_WITH_ROS_REPORT: rclcpp·std_msgs 가 있으면 /packing/report(JSON) 를 보낸다.
// TOYFACTORY_WITH_ROS       : glr_interfaces 도 있으면 /packing_status 도 보낸다.
// 화면(대시보드·Unity)은 /packing/report 만 읽으므로, glr_interfaces 를 빌드하지 않은 PC 에서도
// 결과가 화면에 가도록 둘을 나눴다.
#if defined(TOYFACTORY_WITH_ROS) || defined(TOYFACTORY_WITH_ROS_REPORT)

#include <chrono>
#include <iostream>
#include <limits>
#include <thread>
#include <utility>

#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/float32.hpp>
#include <std_msgs/msg/string.hpp>
#ifdef TOYFACTORY_WITH_ROS
#include <glr_interfaces/msg/packing_status.hpp>
#endif

namespace fr5 {
namespace {

constexpr char kStatusTopic[] = "/packing_status";
constexpr char kReportTopic[] = "/packing/report";
constexpr char kGripperTopic[] = "/fr5/gripper_position";

#ifdef TOYFACTORY_WITH_ROS
// 메시지에는 optional 이 없다. 안 잰 값은 NaN 으로 보낸다 — 0 으로 보내면 정상처럼 보인다.
double OrNaN(const std::optional<double>& value) {
  return value ? *value : std::numeric_limits<double>::quiet_NaN();
}
#endif

}  // namespace

struct PackingPublisher::Impl {
  rclcpp::Node::SharedPtr node;
#ifdef TOYFACTORY_WITH_ROS
  rclcpp::Publisher<glr_interfaces::msg::PackingStatus>::SharedPtr status;
#endif
  rclcpp::Publisher<std_msgs::msg::String>::SharedPtr report;
  // packing_tool 이 혼자 돌 때는 여기서 ROS 를 켜고 끈다. 이미 켜져 있으면 건드리지 않는다.
  bool owns_context = false;
  bool published = false;
};

PackingPublisher::PackingPublisher(bool enabled) {
  if (!enabled) return;
  auto impl = std::make_unique<Impl>();
  if (!rclcpp::ok()) {
    // Ctrl+C 는 하강을 바로 끝내야 하므로 ROS 신호 처리기를 달지 않는다.
    rclcpp::init(0, nullptr, rclcpp::InitOptions(), rclcpp::SignalHandlerOptions::None);
    impl->owns_context = true;
  }
  impl->node = std::make_shared<rclcpp::Node>("packing_tool");
  // 하강은 몇 초에 한 단계씩이라 쌓아 둘 것이 없다. 대신 늦게 붙은 구독자도 마지막 상태를
  // 바로 보도록 transient_local 로 둔다 (화면이 "대기"로 비어 있지 않게).
  const auto qos = rclcpp::QoS(1).transient_local();
#ifdef TOYFACTORY_WITH_ROS
  impl->status = impl->node->create_publisher<glr_interfaces::msg::PackingStatus>(kStatusTopic, qos);
#endif
  impl->report = impl->node->create_publisher<std_msgs::msg::String>(kReportTopic, qos);
  impl_ = std::move(impl);
#ifdef TOYFACTORY_WITH_ROS
  std::cout << "ROS 발행: " << kStatusTopic << " · " << kReportTopic << "\n";
#else
  std::cout << "ROS 발행: " << kReportTopic << " (glr_interfaces 없이 빌드해서 " << kStatusTopic
            << " 는 보내지 않음)\n";
#endif
}

PackingPublisher::~PackingPublisher() {
  if (!impl_) return;
  // 도구는 결과를 보내자마자 끝난다. 바로 끄면 아직 연결되지 않은 구독자(다른 PC 의 화면)가
  // 마지막 결과를 못 받는다. 구독자가 붙기를 잠깐 기다렸다가 전달할 시간을 준다.
  // 구독자가 보인다고 바로 끝내면 안 된다: 다른 PC 의 중계 노드(무선)는 새 발행자와 연결을 맺는 데
  // 0.5 초 넘게 걸릴 때가 있어, 실측(2026-11-30)에서 첫 결과가 대시보드 도메인까지 가지 않았다.
  // 그래서 RELIABLE 구독자가 받았다고 확인(ack)할 때까지 기다린다.
  if (impl_->published) {
    const auto until = std::chrono::steady_clock::now() + std::chrono::seconds(3);
    while (impl_->report->get_subscription_count() == 0 && std::chrono::steady_clock::now() < until) {
      std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(300));
    bool acked = impl_->report->wait_for_all_acked(std::chrono::seconds(3));
#ifdef TOYFACTORY_WITH_ROS
    acked = impl_->status->wait_for_all_acked(std::chrono::seconds(1)) && acked;
#endif
    if (!acked) std::cerr << "[경고] /packing/report 를 받았다는 확인이 3 초 안에 오지 않았습니다.\n";
  }
  const bool owns = impl_->owns_context;
  impl_.reset();
  if (owns) rclcpp::shutdown();
}

bool PackingPublisher::active() const { return impl_ != nullptr; }

void PackingPublisher::Publish(const packing::Report& report) {
  if (!impl_) return;

#ifdef TOYFACTORY_WITH_ROS
  glr_interfaces::msg::PackingStatus msg;
  msg.stamp = impl_->node->now();
  msg.phase = report.phase ? report.phase : "";
  msg.state = report.state;
  msg.stopped = report.stopped;
  msg.gap_mm = OrNaN(report.gap_mm);
  msg.tilt_deg = OrNaN(report.tilt_deg);
  msg.descended_mm = OrNaN(report.descended_mm);
  msg.travel_px = OrNaN(report.travel_px);
  msg.skew_px = OrNaN(report.skew_px);
  msg.follow_ratio = OrNaN(report.follow_ratio);
  impl_->status->publish(msg);
#endif

  std_msgs::msg::String text;
  text.data = packing::to_json(report);
  impl_->report->publish(text);
  impl_->published = true;
}

void PackingPublisher::PublishGripper(float percent) {
  if (!impl_) return;
  auto publisher = impl_->node->create_publisher<std_msgs::msg::Float32>(kGripperTopic, 10);
  // 지난 값을 남기지 않는 토픽이라, 받는 쪽이 연결된 뒤에 보내야 한다.
  const auto until = std::chrono::steady_clock::now() + std::chrono::seconds(3);
  while (publisher->get_subscription_count() == 0 && std::chrono::steady_clock::now() < until) {
    std::this_thread::sleep_for(std::chrono::milliseconds(50));
  }
  std::this_thread::sleep_for(std::chrono::milliseconds(300));
  std_msgs::msg::Float32 msg;
  msg.data = percent;
  publisher->publish(msg);
  if (!publisher->wait_for_all_acked(std::chrono::seconds(3))) {
    std::cerr << "[경고] 그리퍼 값을 받았다는 확인이 3 초 안에 오지 않았습니다.\n";
  }
}

}  // namespace fr5

#else  // ROS 없이 빌드: 껍데기

namespace fr5 {

struct PackingPublisher::Impl {};

PackingPublisher::PackingPublisher(bool enabled) {
  if (enabled) std::cout << "[안내] ROS 없이 빌드해서 --ros 로 발행하지 않습니다.\n";
}
PackingPublisher::~PackingPublisher() = default;
bool PackingPublisher::active() const { return false; }
void PackingPublisher::Publish(const packing::Report&) {}
void PackingPublisher::PublishGripper(float) {}

}  // namespace fr5

#endif
