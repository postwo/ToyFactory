// The packing alignment reference: what "correctly aligned" looked like, kept on disk
// so a restart does not need the four stickers clicked again.
//
// Alignment stays relative to this reference instead of an absolute camera angle. The
// wrist D435 sits about 49 degrees off the tool axis, so an absolute 90 degree target
// is not the aligned pose; the pose captured here is.
#pragma once

#include <array>
#include <cstddef>
#include <optional>
#include <string>

#include "packing_logic.hpp"

namespace packing {

struct StickerReference {
  double x_px = 0, y_px = 0;      // where the sticker sat when the reference was taken
  std::array<int, 3> hsv{};       // sampled color, OpenCV ranges (H 0-179, S/V 0-255)
  int area_px = 0;                // tracked blob area, 0 when it was never measured
};

struct Reference {
  // 4 (fixed camera): box left, box right, lid left, lid right.
  // 2 (wrist camera): left, right of the one object in view (the lid, or the box).
  std::size_t count = 4;
  // Only the first `count` entries are used.
  std::array<StickerReference, 4> stickers{};
  // count 4: lid offset in the box frame (dx px, dy px, angle deg).
  // count 2: midpoint of the pair in the image (x px, y px) and its line angle (deg).
  Offset pose{};
  // Sticker spacing in pixels per pair: box and lid (count 4), or the one pair (count 2).
  std::array<double, 2> spans{};
  // TCP the reference was taken at. The pixels only mean something from that viewpoint,
  // so a guarded descent refuses a reference without one.
  std::optional<TcpPose> tcp{};
};

// Writes the reference as JSON. Returns false when the file cannot be written.
bool save_reference(const std::string& path, const Reference& reference);

// Reads back a file written by save_reference. Returns no value when the file is
// missing, incomplete, or holds values outside the image and color ranges.
std::optional<Reference> load_reference(const std::string& path);

}  // namespace packing
