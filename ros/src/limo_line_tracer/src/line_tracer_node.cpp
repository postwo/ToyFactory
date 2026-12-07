#include <algorithm>
#include <chrono>
#include <deque>
#include <utility>
#include <vector>

#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/compressed_image.hpp>
#include <opencv2/opencv.hpp>

#include <limo_msgs/msg/line_error.hpp>

using namespace std::chrono_literals;

// HLS 색 마스크 + ROI + 모멘트로 라인 중심을 찾는다 (detect_line.py 로직 참고, 로봇 코드는 import 안 함).
// 조향(PID)은 여기서 하지 않는다 — 상태 머신이 /line_error만 보고 담당한다 (계획안 부록 A).
class LineTracerNode : public rclcpp::Node
{
public:
  LineTracerNode()
  : Node("limo_line_tracer_node")
  {
    declare_parameter("roi_x_l", 0);
    declare_parameter("roi_x_h", 640);
    declare_parameter("roi_y_l", 350);
    declare_parameter("roi_y_h", 480);

    // 노란색 테이프 기준 HLS 임계값 (OpenCV HLS: H 0~180, L·S 0~255).
    // 트랙 테이프를 검은색에서 노란색으로 교체해서 명도(L)가 아니라 색상(H)·채도(S)로 잡는다.
    // - H 15~40: 노랑(약 30) 주변. 주황·연두 쪽 조명 편차까지 조금 여유를 둔다.
    // - S 60~: 회색·흰색 바닥과 반사광(채도 낮음)을 걸러낸다.
    // - L 40~220: 그림자 진 어두운 부분과 하얗게 날아간 반사 부분을 뺀다.
    // 실차 카메라 화면으로 확인(2026-11-22): 테이프 H 23~26, L 96~112, S 92~154(5~95%),
    // 바닥 S는 99%가 44 이하 — 그림자 구간 여유로 S 하한을 60으로 둔다.
    declare_parameter("lane_h_l", 15);
    declare_parameter("lane_l_l", 40);
    declare_parameter("lane_s_l", 60);
    declare_parameter("lane_h_h", 40);
    declare_parameter("lane_l_h", 220);
    declare_parameter("lane_s_h", 255);

    // 트랙은 "좌우 경계 테이프 두 줄" 구조라서 ROI 전체를 하나의 블롭으로 보면
    // 코너 등에서 한쪽 테이프만 보일 때 중심이 그쪽으로 쏠려 틀어진다.
    // 좌/우 테이프를 별도 connected component로 찾아 그 중점을 라인 중앙으로 쓴다.
    declare_parameter("min_line_area", 50.0);
    // 한쪽 테이프만 보일 때, 그 테이프 위치 + (좌/우에 맞는 부호)*lane_half_width_px 로
    // 중앙을 추정한다. 자리표시자 값 — 실제 트랙에서 두 테이프가 모두 보이는 프레임의
    // 좌/우 중심점 x 차이의 절반으로 다시 재야 한다.
    declare_parameter("lane_half_width_px", 200.0);
    // 가장 큰 두 블롭의 x거리가 이보다 가까우면 "좌/우 테이프"가 아니라
    // 반사광 등으로 끊긴 같은 테이프 조각으로 보고 1-line 모드로 처리한다.
    declare_parameter("min_line_separation_px", 100.0);
    declare_parameter("fail_window_sec", 1.0);
    // 값은 limo_bringup/config/camera.yaml 에서 바꾼다.
    declare_parameter("image_topic", std::string("/camera/color/image_raw/compressed"));

    load_parameters();

    rclcpp::QoS line_error_qos(1);
    line_error_qos.best_effort();

    line_error_pub_ = create_publisher<limo_msgs::msg::LineError>("/line_error", line_error_qos);
    debug_pub_ = create_publisher<sensor_msgs::msg::CompressedImage>(
      "/limo_line_tracer/debug_image/compressed", 1);

    image_sub_ = create_subscription<sensor_msgs::msg::CompressedImage>(
      get_parameter("image_topic").as_string(),
      rclcpp::SensorDataQoS(),
      std::bind(&LineTracerNode::image_callback, this, std::placeholders::_1));
  }

private:
  void load_parameters()
  {
    roi_x_l_ = get_parameter("roi_x_l").as_int();
    roi_x_h_ = get_parameter("roi_x_h").as_int();
    roi_y_l_ = get_parameter("roi_y_l").as_int();
    roi_y_h_ = get_parameter("roi_y_h").as_int();

    lane_h_l_ = get_parameter("lane_h_l").as_int();
    lane_l_l_ = get_parameter("lane_l_l").as_int();
    lane_s_l_ = get_parameter("lane_s_l").as_int();
    lane_h_h_ = get_parameter("lane_h_h").as_int();
    lane_l_h_ = get_parameter("lane_l_h").as_int();
    lane_s_h_ = get_parameter("lane_s_h").as_int();

    min_line_area_ = get_parameter("min_line_area").as_double();
    lane_half_width_px_ = get_parameter("lane_half_width_px").as_double();
    min_line_separation_px_ = get_parameter("min_line_separation_px").as_double();
    fail_window_sec_ = get_parameter("fail_window_sec").as_double();
  }

  void image_callback(const sensor_msgs::msg::CompressedImage::ConstSharedPtr msg)
  {
    cv::Mat image = cv::imdecode(cv::Mat(msg->data), cv::IMREAD_COLOR);
    if (image.empty()) {
      RCLCPP_WARN(get_logger(), "Failed to decode compressed image");
      return;
    }

    const int x_l = std::clamp(roi_x_l_, 0, image.cols - 1);
    const int x_h = std::clamp(roi_x_h_, x_l + 1, image.cols);
    const int y_l = std::clamp(roi_y_l_, 0, image.rows - 1);
    const int y_h = std::clamp(roi_y_h_, y_l + 1, image.rows);

    cv::Mat roi = image(cv::Range(y_l, y_h), cv::Range(x_l, x_h));
    cv::Mat hls;
    cv::cvtColor(roi, hls, cv::COLOR_BGR2HLS);

    cv::Mat mask;
    cv::inRange(
      hls,
      cv::Scalar(lane_h_l_, lane_l_l_, lane_s_l_),
      cv::Scalar(lane_h_h_, lane_l_h_, lane_s_h_),
      mask);

    const LaneLines lanes = find_lane_lines(mask);
    const double roi_width = static_cast<double>(x_h - x_l);
    const double half_width = roi_width / 2.0;

    bool found = false;
    double center_x = 0.0;
    double error_value = 0.0;

    if (lanes.count == 2) {
      found = true;
      center_x = (lanes.left_x + lanes.right_x) / 2.0;
    } else if (lanes.count == 1) {
      found = true;
      // 한쪽 테이프만 보이면, 그게 ROI 중심 기준 왼쪽인지 오른쪽인지로
      // 어느 경계인지 가정하고 lane_half_width_px만큼 반대쪽으로 옮겨 중앙을 추정한다.
      const double single_x = lanes.left_x;
      center_x = (single_x < half_width)
        ? single_x + lane_half_width_px_
        : single_x - lane_half_width_px_;
    }

    if (found) {
      error_value = (center_x - half_width) / half_width;
      error_value = std::clamp(error_value, -1.0, 1.0);
    }

    update_fail_ratio(found);

    limo_msgs::msg::LineError line_error;
    line_error.stamp = msg->header.stamp;
    line_error.found = found;
    line_error.error = static_cast<float>(error_value);
    line_error.fail_ratio = static_cast<float>(fail_ratio_);
    line_error_pub_->publish(line_error);

    publish_debug_image(image, x_l, x_h, y_l, y_h, lanes, found, center_x);
  }

  struct LaneLines
  {
    int count = 0;
    double left_x = 0.0;
    double left_y = 0.0;
    double right_x = 0.0;
    double right_y = 0.0;
  };

  // mask 안에서 넓이가 min_line_area_ 이상인 블롭을 최대 2개(좌/우 테이프) 찾는다.
  LaneLines find_lane_lines(const cv::Mat & mask)
  {
    cv::Mat labels, stats, centroids;
    const int n = cv::connectedComponentsWithStats(mask, labels, stats, centroids, 8, CV_32S);

    std::vector<std::pair<double, int>> blobs_by_area;  // (area, label)
    for (int label = 1; label < n; ++label) {
      const double area = stats.at<int>(label, cv::CC_STAT_AREA);
      if (area >= min_line_area_) {
        blobs_by_area.emplace_back(area, label);
      }
    }

    std::sort(
      blobs_by_area.begin(), blobs_by_area.end(),
      [](const auto & a, const auto & b) {return a.first > b.first;});

    LaneLines lanes;
    if (blobs_by_area.empty()) {
      return lanes;
    }

    if (blobs_by_area.size() == 1) {
      lanes.count = 1;
      lanes.left_x = centroids.at<double>(blobs_by_area[0].second, 0);
      lanes.left_y = centroids.at<double>(blobs_by_area[0].second, 1);
      return lanes;
    }

    // 가장 큰 두 블롭을 좌/우 테이프 후보로 본다.
    int label_a = blobs_by_area[0].second;
    int label_b = blobs_by_area[1].second;
    double ax = centroids.at<double>(label_a, 0);
    double ay = centroids.at<double>(label_a, 1);
    double bx = centroids.at<double>(label_b, 0);
    double by = centroids.at<double>(label_b, 1);

    if (std::abs(ax - bx) < min_line_separation_px_) {
      // 너무 가까움 — 반사광 등으로 끊긴 같은 테이프 조각일 가능성이 높다.
      // 더 큰 블롭 하나만 1-line으로 쓴다.
      lanes.count = 1;
      lanes.left_x = ax;
      lanes.left_y = ay;
      return lanes;
    }

    lanes.count = 2;
    if (ax <= bx) {
      lanes.left_x = ax; lanes.left_y = ay;
      lanes.right_x = bx; lanes.right_y = by;
    } else {
      lanes.left_x = bx; lanes.left_y = by;
      lanes.right_x = ax; lanes.right_y = ay;
    }
    return lanes;
  }

  void update_fail_ratio(bool found)
  {
    const auto now = std::chrono::steady_clock::now();
    history_.emplace_back(now, found);

    while (!history_.empty() &&
      std::chrono::duration<double>(now - history_.front().first).count() > fail_window_sec_)
    {
      history_.pop_front();
    }

    if (history_.empty()) {
      fail_ratio_ = 0.0;
      return;
    }

    const size_t fail_count = std::count_if(
      history_.begin(), history_.end(),
      [](const auto & entry) {return !entry.second;});
    fail_ratio_ = static_cast<double>(fail_count) / static_cast<double>(history_.size());
  }

  void publish_debug_image(
    const cv::Mat & image, int x_l, int x_h, int y_l, int y_h,
    const LaneLines & lanes, bool found, double center_x)
  {
    if (debug_pub_->get_subscription_count() == 0) {
      return;
    }

    cv::Mat debug_image = image.clone();
    cv::rectangle(debug_image, cv::Point(x_l, y_l), cv::Point(x_h, y_h), cv::Scalar(0, 255, 0), 2);

    const int ref_x = x_l + (x_h - x_l) / 2;
    cv::line(debug_image, cv::Point(ref_x, y_l), cv::Point(ref_x, y_h), cv::Scalar(0, 255, 0), 1);

    if (lanes.count >= 1) {
      // 검출된 테이프(들)는 녹색 점.
      cv::circle(
        debug_image, cv::Point(x_l + static_cast<int>(lanes.left_x), y_l + static_cast<int>(lanes.left_y)),
        5, cv::Scalar(0, 200, 0), -1);
    }
    if (lanes.count == 2) {
      cv::circle(
        debug_image, cv::Point(x_l + static_cast<int>(lanes.right_x), y_l + static_cast<int>(lanes.right_y)),
        5, cv::Scalar(0, 200, 0), -1);
    }

    if (found) {
      // 계산된(또는 한쪽만 보여 추정된) 라인 중앙은 파란 점.
      const int cy = (lanes.count == 2)
        ? static_cast<int>((lanes.left_y + lanes.right_y) / 2.0)
        : static_cast<int>(lanes.left_y);
      cv::circle(
        debug_image, cv::Point(x_l + static_cast<int>(center_x), y_l + cy),
        6, cv::Scalar(255, 0, 0), -1);
      if (lanes.count == 1) {
        cv::putText(
          debug_image, "1-LINE EST", cv::Point(x_l, y_l - 10),
          cv::FONT_HERSHEY_SIMPLEX, 0.6, cv::Scalar(0, 165, 255), 2);
      }
    } else {
      cv::putText(
        debug_image, "NOT FOUND", cv::Point(x_l, y_l - 10),
        cv::FONT_HERSHEY_SIMPLEX, 0.6, cv::Scalar(0, 0, 255), 2);
    }

    std::vector<uchar> buffer;
    cv::imencode(".jpg", debug_image, buffer);

    sensor_msgs::msg::CompressedImage out;
    out.header.stamp = now();
    out.format = "jpeg";
    out.data = std::move(buffer);
    debug_pub_->publish(out);
  }

  rclcpp::Subscription<sensor_msgs::msg::CompressedImage>::SharedPtr image_sub_;
  rclcpp::Publisher<limo_msgs::msg::LineError>::SharedPtr line_error_pub_;
  rclcpp::Publisher<sensor_msgs::msg::CompressedImage>::SharedPtr debug_pub_;

  int roi_x_l_, roi_x_h_, roi_y_l_, roi_y_h_;
  int lane_h_l_, lane_l_l_, lane_s_l_, lane_h_h_, lane_l_h_, lane_s_h_;
  double min_line_area_;
  double lane_half_width_px_;
  double min_line_separation_px_;
  double fail_window_sec_;

  double fail_ratio_ = 0.0;
  std::deque<std::pair<std::chrono::steady_clock::time_point, bool>> history_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<LineTracerNode>());
  rclcpp::shutdown();
  return 0;
}
