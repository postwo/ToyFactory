#include "packing_camera_ros.hpp"

#include <stdexcept>

#ifdef TOYFACTORY_WITH_ROS_CAMERA

#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <iostream>
#include <mutex>
#include <thread>
#include <vector>

#include <opencv2/imgcodecs.hpp>
#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/camera_info.hpp>
#include <sensor_msgs/msg/compressed_image.hpp>
#include <sensor_msgs/msg/image.hpp>

namespace fr5 {

struct RosImageSource::Impl {
  rclcpp::Context::SharedPtr context;
  rclcpp::Node::SharedPtr node;
  rclcpp::Subscription<sensor_msgs::msg::CompressedImage>::SharedPtr subscription;
  std::unique_ptr<rclcpp::executors::SingleThreadedExecutor> executor;
  std::thread spinner;

  std::mutex mutex;
  std::condition_variable arrived;
  std::vector<std::uint8_t> latest;  // 가장 최근 압축 영상 (풀기는 읽을 때 한다)
  std::uint64_t count = 0;           // 지금까지 받은 영상 수

  ~Impl() {
    if (executor) executor->cancel();
    if (spinner.joinable()) spinner.join();
    subscription.reset();
    node.reset();
    if (context) context->shutdown("packing_tool camera done");
  }
};

RosImageSource::RosImageSource(const std::string& topic, int timeout_ms)
    : impl_(std::make_unique<Impl>()) {
  // packing_tool 의 다른 ROS 사용(--ros 발행)과 섞이지 않게 자기 컨텍스트를 따로 쓴다.
  // Ctrl+C 는 프로그램을 끝내야 하므로 ROS 신호 처리기를 달지 않는다.
  impl_->context = std::make_shared<rclcpp::Context>();
  impl_->context->init(0, nullptr);
  rclcpp::NodeOptions options;
  options.context(impl_->context);
  impl_->node = std::make_shared<rclcpp::Node>("packing_tool_camera", options);
  Impl* impl = impl_.get();
  impl_->subscription = impl_->node->create_subscription<sensor_msgs::msg::CompressedImage>(
      topic, rclcpp::SensorDataQoS(),
      [impl](sensor_msgs::msg::CompressedImage::ConstSharedPtr msg) {
        {
          std::lock_guard<std::mutex> lock(impl->mutex);
          impl->latest.assign(msg->data.begin(), msg->data.end());
          ++impl->count;
        }
        impl->arrived.notify_all();
      });
  rclcpp::ExecutorOptions exec_options;
  exec_options.context = impl_->context;
  impl_->executor = std::make_unique<rclcpp::executors::SingleThreadedExecutor>(exec_options);
  impl_->executor->add_node(impl_->node);
  impl_->spinner = std::thread([impl] { impl->executor->spin(); });

  std::unique_lock<std::mutex> lock(impl_->mutex);
  if (!impl_->arrived.wait_for(lock, std::chrono::milliseconds(timeout_ms),
                               [this] { return impl_->count > 0; })) {
    throw std::runtime_error("ROS 영상이 오지 않습니다: " + topic +
                             " (ROS_DOMAIN_ID 와 카메라 노드를 확인하세요)");
  }
  std::cout << "카메라: ROS 토픽 " << topic << "\n";
}

RosImageSource::~RosImageSource() = default;

bool RosImageSource::Read(cv::Mat& bgr, bool fresh, int timeout_ms) {
  std::vector<std::uint8_t> data;
  {
    std::unique_lock<std::mutex> lock(impl_->mutex);
    const std::uint64_t want = impl_->count + (fresh ? 2 : 1);
    if (!impl_->arrived.wait_for(lock, std::chrono::milliseconds(timeout_ms),
                                 [&] { return impl_->count >= want; })) {
      return false;
    }
    data = impl_->latest;
  }
  bgr = cv::imdecode(data, cv::IMREAD_COLOR);
  return !bgr.empty();
}

struct RosDepthSource::Impl {
  rclcpp::Context::SharedPtr context;
  rclcpp::Node::SharedPtr node;
  rclcpp::Subscription<sensor_msgs::msg::Image>::SharedPtr depth_sub;
  rclcpp::Subscription<sensor_msgs::msg::CameraInfo>::SharedPtr info_sub;
  std::unique_ptr<rclcpp::executors::SingleThreadedExecutor> executor;
  std::thread spinner;

  mutable std::mutex mutex;
  std::condition_variable arrived;
  sensor_msgs::msg::Image::ConstSharedPtr latest;
  std::uint64_t count = 0;
  DepthIntrinsics intrinsics;
  bool have_info = false;

  ~Impl() {
    if (executor) executor->cancel();
    if (spinner.joinable()) spinner.join();
    depth_sub.reset();
    info_sub.reset();
    node.reset();
    if (context) context->shutdown("packing_tool depth done");
  }
};

RosDepthSource::RosDepthSource(const std::string& depth_topic, const std::string& info_topic,
                               int timeout_ms)
    : impl_(std::make_unique<Impl>()) {
  impl_->context = std::make_shared<rclcpp::Context>();
  impl_->context->init(0, nullptr);
  rclcpp::NodeOptions options;
  options.context(impl_->context);
  impl_->node = std::make_shared<rclcpp::Node>("packing_tool_depth", options);
  Impl* impl = impl_.get();
  impl_->depth_sub = impl_->node->create_subscription<sensor_msgs::msg::Image>(
      depth_topic, rclcpp::SensorDataQoS(), [impl](sensor_msgs::msg::Image::ConstSharedPtr msg) {
        {
          std::lock_guard<std::mutex> lock(impl->mutex);
          impl->latest = msg;
          ++impl->count;
        }
        impl->arrived.notify_all();
      });
  impl_->info_sub = impl_->node->create_subscription<sensor_msgs::msg::CameraInfo>(
      info_topic, rclcpp::SensorDataQoS(),
      [impl](sensor_msgs::msg::CameraInfo::ConstSharedPtr msg) {
        {
          std::lock_guard<std::mutex> lock(impl->mutex);
          impl->intrinsics = {msg->k[0], msg->k[4], msg->k[2], msg->k[5],
                              static_cast<int>(msg->width), static_cast<int>(msg->height)};
          impl->have_info = true;
        }
        impl->arrived.notify_all();
      });
  rclcpp::ExecutorOptions exec_options;
  exec_options.context = impl_->context;
  impl_->executor = std::make_unique<rclcpp::executors::SingleThreadedExecutor>(exec_options);
  impl_->executor->add_node(impl_->node);
  impl_->spinner = std::thread([impl] { impl->executor->spin(); });

  std::unique_lock<std::mutex> lock(impl_->mutex);
  if (!impl_->arrived.wait_for(lock, std::chrono::milliseconds(timeout_ms),
                               [this] { return impl_->count > 0 && impl_->have_info; })) {
    throw std::runtime_error("ROS 뎁스가 오지 않습니다: " + depth_topic + ", " + info_topic +
                             " (ROS_DOMAIN_ID 와 카메라 노드를 확인하세요)");
  }
  if (impl_->latest->encoding != "16UC1" && impl_->latest->encoding != "mono16") {
    throw std::runtime_error("뎁스 인코딩이 16UC1 이 아닙니다: " + impl_->latest->encoding);
  }
  std::cout << "뎁스: ROS 토픽 " << depth_topic << " (" << impl_->latest->width << "x"
            << impl_->latest->height << ")\n";
}

RosDepthSource::~RosDepthSource() = default;

bool RosDepthSource::Read(cv::Mat& depth_mm, int timeout_ms) {
  sensor_msgs::msg::Image::ConstSharedPtr msg;
  {
    std::unique_lock<std::mutex> lock(impl_->mutex);
    const std::uint64_t want = impl_->count + 1;
    if (!impl_->arrived.wait_for(lock, std::chrono::milliseconds(timeout_ms),
                                 [&] { return impl_->count >= want; })) {
      return false;
    }
    msg = impl_->latest;
  }
  if (msg->encoding != "16UC1" && msg->encoding != "mono16") return false;
  const cv::Mat view(static_cast<int>(msg->height), static_cast<int>(msg->width), CV_16UC1,
                     const_cast<std::uint8_t*>(msg->data.data()), msg->step);
  view.copyTo(depth_mm);
  return true;
}

DepthIntrinsics RosDepthSource::intrinsics() const {
  std::lock_guard<std::mutex> lock(impl_->mutex);
  return impl_->intrinsics;
}

}  // namespace fr5

#else

namespace fr5 {

struct RosImageSource::Impl {};

RosImageSource::RosImageSource(const std::string& topic, int) {
  throw std::runtime_error("ROS 없이 빌드해서 ROS 영상(" + topic +
                           ")을 받을 수 없습니다. rclcpp·sensor_msgs 를 찾게 다시 빌드하세요.");
}

RosImageSource::~RosImageSource() = default;

bool RosImageSource::Read(cv::Mat&, bool, int) { return false; }

struct RosDepthSource::Impl {};

RosDepthSource::RosDepthSource(const std::string& depth_topic, const std::string&, int) {
  throw std::runtime_error("ROS 없이 빌드해서 ROS 뎁스(" + depth_topic +
                           ")를 받을 수 없습니다. rclcpp·sensor_msgs 를 찾게 다시 빌드하세요.");
}

RosDepthSource::~RosDepthSource() = default;

bool RosDepthSource::Read(cv::Mat&, int) { return false; }

DepthIntrinsics RosDepthSource::intrinsics() const { return {}; }

}  // namespace fr5

#endif
