#include <limits>
#include <string>
#include <vector>

#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/compressed_image.hpp>
#include <sensor_msgs/msg/camera_info.hpp>
#include <opencv2/opencv.hpp>
#include <opencv2/objdetect/aruco_detector.hpp>
#include <opencv2/calib3d.hpp>

#include <limo_msgs/msg/station_marker.hpp>

// ArUco 마커로 스테이션 도착을 인식한다 (계획안 부록 A: StationMarker.msg).
// 조향·정지 판단은 여기서 하지 않는다 — 상태 머신이 /station만 보고 담당한다.
class StationNode : public rclcpp::Node
{
public:
  StationNode()
  : Node("limo_station_node")
  {
    declare_parameter("aruco_dictionary", std::string("DICT_4X4_50"));
    declare_parameter("marker_length_m", 0.10);
    // 값은 limo_bringup/config/camera.yaml 에서 바꾼다.
    declare_parameter("image_topic", std::string("/camera/color/image_raw/compressed"));
    declare_parameter("camera_info_topic", std::string("/camera/color/camera_info"));

    const std::string dict_name = get_parameter("aruco_dictionary").as_string();
    marker_length_m_ = get_parameter("marker_length_m").as_double();
    dictionary_ = cv::aruco::getPredefinedDictionary(dictionary_name_to_id(dict_name));

    rclcpp::QoS station_qos(1);
    station_qos.best_effort();

    station_pub_ = create_publisher<limo_msgs::msg::StationMarker>("/station", station_qos);
    debug_pub_ = create_publisher<sensor_msgs::msg::CompressedImage>(
      "/limo_station/debug_image/compressed", 1);

    camera_info_sub_ = create_subscription<sensor_msgs::msg::CameraInfo>(
      get_parameter("camera_info_topic").as_string(),
      rclcpp::SensorDataQoS(),
      std::bind(&StationNode::camera_info_callback, this, std::placeholders::_1));

    image_sub_ = create_subscription<sensor_msgs::msg::CompressedImage>(
      get_parameter("image_topic").as_string(),
      rclcpp::SensorDataQoS(),
      std::bind(&StationNode::image_callback, this, std::placeholders::_1));
  }

private:
  static cv::aruco::PredefinedDictionaryType dictionary_name_to_id(const std::string & name)
  {
    // 지금은 이 프로젝트에서 실제로 쓰는 사전만 매핑한다. 다른 사전이 필요하면 추가한다.
    if (name == "DICT_4X4_50") {return cv::aruco::DICT_4X4_50;}
    if (name == "DICT_4X4_100") {return cv::aruco::DICT_4X4_100;}
    if (name == "DICT_5X5_50") {return cv::aruco::DICT_5X5_50;}
    if (name == "DICT_6X6_50") {return cv::aruco::DICT_6X6_50;}
    return cv::aruco::DICT_4X4_50;
  }

  void camera_info_callback(const sensor_msgs::msg::CameraInfo::ConstSharedPtr msg)
  {
    camera_matrix_ = (cv::Mat_<double>(3, 3) <<
      msg->k[0], msg->k[1], msg->k[2],
      msg->k[3], msg->k[4], msg->k[5],
      msg->k[6], msg->k[7], msg->k[8]);
    dist_coeffs_ = cv::Mat(msg->d.size(), 1, CV_64F);
    for (size_t i = 0; i < msg->d.size(); ++i) {
      dist_coeffs_.at<double>(static_cast<int>(i)) = msg->d[i];
    }
    have_camera_info_ = true;
  }

  void image_callback(const sensor_msgs::msg::CompressedImage::ConstSharedPtr msg)
  {
    if (!have_camera_info_) {
      return;  // 내재 파라미터 없이는 자세 추정을 할 수 없다.
    }

    cv::Mat image = cv::imdecode(cv::Mat(msg->data), cv::IMREAD_COLOR);
    if (image.empty()) {
      RCLCPP_WARN(get_logger(), "Failed to decode compressed image");
      return;
    }

    std::vector<int> ids;
    std::vector<std::vector<cv::Point2f>> corners, rejected;
    cv::aruco::ArucoDetector detector(dictionary_, detector_params_);
    detector.detectMarkers(image, corners, ids, rejected);

    limo_msgs::msg::StationMarker station;
    station.stamp = msg->header.stamp;

    if (ids.empty()) {
      station.found = false;
      station.marker_id = -1;
      station.x = std::numeric_limits<float>::quiet_NaN();
      station.y = std::numeric_limits<float>::quiet_NaN();
      station.yaw = std::numeric_limits<float>::quiet_NaN();
      station.size_ratio = std::numeric_limits<float>::quiet_NaN();
    } else {
      // 한 프레임에 마커가 여러 개 보이는 상황은 가정하지 않는다 — 첫 번째로 검출된 것을 쓴다.
      const size_t idx = 0;

      // 마커 네 변의 평균 길이(px) / 이미지 가로폭 — solvePnP 성패와 무관하게, 코너만
      // 검출되면 항상 구할 수 있는 근접도 지표.
      double side_sum_px = 0.0;
      for (size_t i = 0; i < 4; ++i) {
        side_sum_px += cv::norm(corners[idx][i] - corners[idx][(i + 1) % 4]);
      }
      const float size_ratio =
        static_cast<float>((side_sum_px / 4.0) / static_cast<double>(image.cols));

      const double half = marker_length_m_ / 2.0;
      std::vector<cv::Point3f> object_points = {
        {static_cast<float>(-half), static_cast<float>(half), 0.0f},
        {static_cast<float>(half), static_cast<float>(half), 0.0f},
        {static_cast<float>(half), static_cast<float>(-half), 0.0f},
        {static_cast<float>(-half), static_cast<float>(-half), 0.0f},
      };

      cv::Vec3d rvec, tvec;
      const bool ok = cv::solvePnP(
        object_points, corners[idx], camera_matrix_, dist_coeffs_, rvec, tvec);

      if (ok) {
        cv::Mat rot;
        cv::Rodrigues(rvec, rot);
        // 카메라가 본 마커 자세(rot, tvec)를 뒤집어서, 마커 기준 카메라(≈LIMO) 위치를 구한다.
        cv::Mat rot_inv = rot.t();
        cv::Mat t_inv = -rot_inv * cv::Mat(tvec);

        // 좌표계 정의(이 노드 한정): 마커의 로컬 X(마커면 기준 좌우), Z(마커면에서 바깥쪽,
        // 즉 카메라/LIMO까지의 거리)를 각각 x, y로 보고한다. yaw는 마커의 Y(수직)축을
        // 기준으로 한 카메라의 좌우 회전이다. 정밀 정차 제어에 쓰려면 실제 사용할 때
        // 이 축 정의가 맞는지 실측으로 다시 확인해야 한다.
        station.found = true;
        station.marker_id = static_cast<int8_t>(ids[idx]);
        station.x = static_cast<float>(t_inv.at<double>(0));
        station.y = static_cast<float>(t_inv.at<double>(2));
        station.yaw = static_cast<float>(std::atan2(rot_inv.at<double>(0, 2), rot_inv.at<double>(2, 2)));
        station.size_ratio = size_ratio;
      } else {
        station.found = false;
        station.marker_id = -1;
        station.x = std::numeric_limits<float>::quiet_NaN();
        station.y = std::numeric_limits<float>::quiet_NaN();
        station.yaw = std::numeric_limits<float>::quiet_NaN();
        station.size_ratio = std::numeric_limits<float>::quiet_NaN();
      }
    }

    station_pub_->publish(station);
    publish_debug_image(image, corners, ids);
  }

  void publish_debug_image(
    const cv::Mat & image,
    const std::vector<std::vector<cv::Point2f>> & corners,
    const std::vector<int> & ids)
  {
    if (debug_pub_->get_subscription_count() == 0) {
      return;
    }

    cv::Mat debug_image = image.clone();
    if (!ids.empty()) {
      cv::aruco::drawDetectedMarkers(debug_image, corners, ids);
    }

    std::vector<uchar> buf;
    cv::imencode(".jpg", debug_image, buf);

    sensor_msgs::msg::CompressedImage debug_msg;
    debug_msg.format = "jpeg";
    debug_msg.data = buf;
    debug_pub_->publish(debug_msg);
  }

  cv::aruco::Dictionary dictionary_;
  cv::aruco::DetectorParameters detector_params_;
  double marker_length_m_;

  cv::Mat camera_matrix_;
  cv::Mat dist_coeffs_;
  bool have_camera_info_ = false;

  rclcpp::Publisher<limo_msgs::msg::StationMarker>::SharedPtr station_pub_;
  rclcpp::Publisher<sensor_msgs::msg::CompressedImage>::SharedPtr debug_pub_;
  rclcpp::Subscription<sensor_msgs::msg::CameraInfo>::SharedPtr camera_info_sub_;
  rclcpp::Subscription<sensor_msgs::msg::CompressedImage>::SharedPtr image_sub_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<StationNode>());
  rclcpp::shutdown();
  return 0;
}
