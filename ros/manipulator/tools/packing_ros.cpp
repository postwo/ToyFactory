#include "packing_ros.hpp"

#ifdef TOYFACTORY_WITH_ROS

#include <iostream>
#include <limits>
#include <utility>

#include <glr_interfaces/msg/packing_status.hpp>
#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/string.hpp>

namespace fr5 {
namespace {

constexpr char kStatusTopic[] = "/packing_status";
constexpr char kReportTopic[] = "/packing/report";

// 메시지에는 optional 이 없다. 안 잰 값은 NaN 으로 보낸다 — 0 으로 보내면 정상처럼 보인다.
double OrNaN(const std::optional<double>& value) {
  return value ? *value : std::numeric_limits<double>::quiet_NaN();
}

}  // namespace

struct PackingPublisher::Impl {
  rclcpp::Node::SharedPtr node;
  rclcpp::Publisher<glr_interfaces::msg::PackingStatus>::SharedPtr status;
  rclcpp::Publisher<std_msgs::msg::String>::SharedPtr report;
  // packing_tool 이 혼자 돌 때는 여기서 ROS 를 켜고 끈다. 이미 켜져 있으면 건드리지 않는다.
  bool owns_context = false;
};

PackingPublisher::PackingPublisher(bool enabled) {
  if (!enabled) return;
  auto impl = std::make_unique<Impl>();
  if (!rclcpp::ok()) {
    rclcpp::init(0, nullptr);
    impl->owns_context = true;
  }
  impl->node = std::make_shared<rclcpp::Node>("packing_tool");
  // 하강은 몇 초에 한 단계씩이라 쌓아 둘 것이 없다. 대신 늦게 붙은 구독자도 마지막 상태를
  // 바로 보도록 transient_local 로 둔다 (화면이 "대기"로 비어 있지 않게).
  const auto qos = rclcpp::QoS(1).transient_local();
  impl->status = impl->node->create_publisher<glr_interfaces::msg::PackingStatus>(kStatusTopic, qos);
  impl->report = impl->node->create_publisher<std_msgs::msg::String>(kReportTopic, qos);
  impl_ = std::move(impl);
  std::cout << "ROS 발행: " << kStatusTopic << " · " << kReportTopic << "\n";
}

PackingPublisher::~PackingPublisher() {
  if (impl_ && impl_->owns_context) rclcpp::shutdown();
}

bool PackingPublisher::active() const { return impl_ != nullptr; }

void PackingPublisher::Publish(const packing::Report& report) {
  if (!impl_) return;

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

  std_msgs::msg::String text;
  text.data = packing::to_json(report);
  impl_->report->publish(text);
}

}  // namespace fr5

#else  // ROS 없이 빌드: 껍데기

namespace fr5 {

struct PackingPublisher::Impl {};

PackingPublisher::PackingPublisher(bool) {}
PackingPublisher::~PackingPublisher() = default;
bool PackingPublisher::active() const { return false; }
void PackingPublisher::Publish(const packing::Report&) {}

}  // namespace fr5

#endif  // TOYFACTORY_WITH_ROS
