#include "packing_reference.hpp"

#include <cctype>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iterator>
#include <sstream>

namespace packing {
namespace {

constexpr double kMaxPixel = 10000;   // far beyond any frame this camera delivers
constexpr double kMaxMm = 5000;       // far beyond the FR5 reach
constexpr const char* kStickerKeys[] = {"box_left", "box_right", "lid_left", "lid_right"};
constexpr const char* kPairKeys[] = {"left", "right"};

// Position just past the colon that follows "key", searching from `from`.
std::optional<std::size_t> field(const std::string& text, const std::string& key,
                                 std::size_t from = 0, std::size_t until = std::string::npos) {
  const std::string quoted = '"' + key + '"';
  const std::size_t at = text.find(quoted, from);
  if (at == std::string::npos || at >= until) return std::nullopt;
  const std::size_t colon = text.find(':', at + quoted.size());
  if (colon == std::string::npos || colon >= until) return std::nullopt;
  return colon + 1;
}

// Reads one number, skipping the punctuation that can precede it in this schema.
bool read_number(const std::string& text, std::size_t& at, double& out) {
  while (at < text.size()) {
    const unsigned char c = static_cast<unsigned char>(text[at]);
    if (std::isspace(c) || c == ',' || c == '[') ++at;
    else break;
  }
  const char* begin = text.c_str() + at;
  char* end = nullptr;
  const double value = std::strtod(begin, &end);
  if (end == begin || !std::isfinite(value)) return false;
  at += static_cast<std::size_t>(end - begin);
  out = value;
  return true;
}

bool read_numbers(const std::string& text, std::size_t at, double* out, std::size_t count) {
  for (std::size_t i = 0; i < count; ++i) {
    if (!read_number(text, at, out[i])) return false;
  }
  return true;
}

bool read_field(const std::string& text, const std::string& key, double& out,
                std::size_t from = 0, std::size_t until = std::string::npos) {
  const auto at = field(text, key, from, until);
  if (!at) return false;
  std::size_t pos = *at;
  return read_number(text, pos, out);
}

bool in_range(double value, double limit) {
  return std::isfinite(value) && std::abs(value) <= limit;
}

bool read_sticker(const std::string& text, std::size_t from, std::size_t until,
                  StickerReference& out) {
  double hsv[3]{};
  double area = 0;
  const auto hsv_at = field(text, "hsv", from, until);
  if (!read_field(text, "x_px", out.x_px, from, until)
      || !read_field(text, "y_px", out.y_px, from, until)
      || !hsv_at || !read_numbers(text, *hsv_at, hsv, 3)
      || !read_field(text, "area_px", area, from, until)) {
    return false;
  }
  if (out.x_px < 0 || out.x_px > kMaxPixel || out.y_px < 0 || out.y_px > kMaxPixel) return false;
  if (hsv[0] < 0 || hsv[0] > 179 || hsv[1] < 0 || hsv[1] > 255 || hsv[2] < 0 || hsv[2] > 255) {
    return false;
  }
  if (area < 0 || area > kMaxPixel * kMaxPixel) return false;
  for (std::size_t i = 0; i < out.hsv.size(); ++i) out.hsv[i] = static_cast<int>(std::lround(hsv[i]));
  out.area_px = static_cast<int>(std::lround(area));
  return true;
}

}  // namespace

bool save_reference(const std::string& path, const Reference& reference) {
  std::ostringstream text;
  text << std::setprecision(10);
  if (reference.count != 2 && reference.count != 4) return false;
  const std::size_t pairs = reference.count / 2;
  text << "{\n  \"count\": " << reference.count << ",\n  \"stickers\": [\n";
  for (std::size_t i = 0; i < reference.count; ++i) {
    const auto& sticker = reference.stickers[i];
    text << "    {\"name\": \"" << (reference.count == 2 ? kPairKeys[i] : kStickerKeys[i]) << "\""
         << ", \"x_px\": " << sticker.x_px << ", \"y_px\": " << sticker.y_px
         << ", \"hsv\": [" << sticker.hsv[0] << ", " << sticker.hsv[1] << ", "
         << sticker.hsv[2] << "]"
         << ", \"area_px\": " << sticker.area_px << "}"
         << (i + 1 < reference.count ? "," : "") << "\n";
  }
  text << "  ],\n  \"pose\": {\"dx_px\": " << reference.pose[0]
       << ", \"dy_px\": " << reference.pose[1]
       << ", \"angle_deg\": " << reference.pose[2] << "},\n"
       << "  \"spans_px\": [" << reference.spans[0];
  if (pairs == 2) text << ", " << reference.spans[1];
  text << "]";
  if (reference.tcp) {
    const auto& tcp = *reference.tcp;
    text << ",\n  \"tcp\": {\"x_mm\": " << tcp.x_mm << ", \"y_mm\": " << tcp.y_mm
         << ", \"z_mm\": " << tcp.z_mm << ", \"rx_deg\": " << tcp.rx_deg
         << ", \"ry_deg\": " << tcp.ry_deg << ", \"rz_deg\": " << tcp.rz_deg << "}";
  }
  text << "\n}\n";

  std::ofstream file(path, std::ios::trunc);
  if (!file) return false;
  file << text.str();
  return file.good();
}

std::optional<Reference> load_reference(const std::string& path) {
  std::ifstream file(path);
  if (!file) return std::nullopt;
  const std::string text{std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
  if (text.empty()) return std::nullopt;

  Reference reference;
  // Files written before the wrist camera have no count: they hold four stickers.
  double count = 4;
  if (field(text, "count") && !read_field(text, "count", count)) return std::nullopt;
  if (count != 2 && count != 4) return std::nullopt;
  reference.count = static_cast<std::size_t>(count);
  const std::size_t pairs = reference.count / 2;

  const auto stickers_at = field(text, "stickers");
  if (!stickers_at) return std::nullopt;
  std::size_t cursor = *stickers_at;
  for (std::size_t i = 0; i < reference.count; ++i) {
    auto& sticker = reference.stickers[i];
    const std::size_t open = text.find('{', cursor);
    const std::size_t close = open == std::string::npos ? std::string::npos
                                                        : text.find('}', open);
    // Every sticker object in this schema is flat, so the next brace closes it.
    if (close == std::string::npos || !read_sticker(text, open, close, sticker)) return std::nullopt;
    cursor = close + 1;
  }

  double pose[3]{};
  double spans[2]{};
  const auto spans_at = field(text, "spans_px");
  if (!read_field(text, "dx_px", pose[0]) || !read_field(text, "dy_px", pose[1])
      || !read_field(text, "angle_deg", pose[2])
      || !spans_at || !read_numbers(text, *spans_at, spans, pairs)) {
    return std::nullopt;
  }
  if (!in_range(pose[0], kMaxPixel) || !in_range(pose[1], kMaxPixel)
      || !in_range(pose[2], 360)) {
    return std::nullopt;
  }
  for (std::size_t i = 0; i < pairs; ++i) {
    if (!(spans[i] > 0) || spans[i] > kMaxPixel) return std::nullopt;
    reference.spans[i] = spans[i];
  }
  for (std::size_t i = 0; i < reference.pose.size(); ++i) reference.pose[i] = pose[i];

  if (field(text, "tcp")) {
    TcpPose tcp{};
    if (!read_field(text, "x_mm", tcp.x_mm) || !read_field(text, "y_mm", tcp.y_mm)
        || !read_field(text, "z_mm", tcp.z_mm) || !read_field(text, "rx_deg", tcp.rx_deg)
        || !read_field(text, "ry_deg", tcp.ry_deg) || !read_field(text, "rz_deg", tcp.rz_deg)) {
      return std::nullopt;
    }
    if (!in_range(tcp.x_mm, kMaxMm) || !in_range(tcp.y_mm, kMaxMm) || !in_range(tcp.z_mm, kMaxMm)
        || !in_range(tcp.rx_deg, 360) || !in_range(tcp.ry_deg, 360) || !in_range(tcp.rz_deg, 360)) {
      return std::nullopt;
    }
    reference.tcp = tcp;
  }
  return reference;
}

}  // namespace packing
