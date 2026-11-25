// Colored sticker tracking for packing: four stickers (box left/right, lid left/right)
// followed through the wrist camera's color image.
//
// The preview and the guarded descent share this tracker so both read the same pixels
// from the same reference file.
#pragma once

#include <array>
#include <cstddef>
#include <optional>
#include <string>
#include <vector>

#include <opencv2/core.hpp>

#include "packing_logic.hpp"
#include "packing_reference.hpp"

namespace packing {

constexpr std::size_t kStickerCount = 4;
extern const char* const kStickerLabels[kStickerCount];

struct TrackResult {
  // Per sticker, in kStickerLabels order; empty where the sticker was not found.
  std::array<std::optional<cv::Point2d>, kStickerCount> points{};
  // Lid offset in the box frame (dx px, dy px, angle deg), only when all four are found
  // and none of them collided.
  std::optional<Offset> pose{};
  // Why a sticker is missing. Empty while all four are tracked.
  std::string status;
};

class StickerTracker {
 public:
  explicit StickerTracker(int min_area = 30);

  // Adds one clicked sticker, in kStickerLabels order. Rejects pixels too dark or too
  // washed out to follow, and ignores clicks past the fourth.
  bool add(const cv::Mat& hsv, int x, int y);
  std::size_t count() const { return markers_.size(); }
  void clear();

  // Follows the markers in this frame and moves them to their new centers.
  TrackResult track(const cv::Mat& hsv);

  const std::optional<Reference>& reference() const { return reference_; }

  // Stores this frame's pose and the current sticker colors as the reference. Needs all
  // four markers. Pass the TCP when a robot is connected; a descent needs it.
  bool capture(const Offset& pose, std::optional<TcpPose> tcp);

  // Takes markers and reference from a file, so no clicking is needed after a restart.
  void restore(const Reference& reference);

  // Alignment error against the reference pose, for AlignmentGate. Relative to the
  // reference, never to an absolute camera angle.
  std::optional<Offset> alignment_error(const std::optional<Offset>& pose) const;

  // How far the lid stickers have travelled from the reference, in pixels: the larger
  // of the two. Empty when a lid sticker was not found or no reference is loaded, which
  // the slip monitor treats as a stop.
  std::optional<double> lid_travel_px(const TrackResult& result) const;

 private:
  struct Marker {
    cv::Point2d center;
    cv::Vec3b color;
    int area = 0;
  };

  int min_area_;
  std::vector<Marker> markers_;
  std::optional<Reference> reference_;
};

}  // namespace packing
