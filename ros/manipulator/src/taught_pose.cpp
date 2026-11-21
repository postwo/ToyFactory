#include "taught_pose.hpp"

#include <iomanip>
#include <iostream>
#include <sstream>

namespace fr5 {

const char* TaughtPose::CsvHeader() { return "name,j1,j2,j3,j4,j5,j6,x,y,z,rx,ry,rz"; }

std::string TaughtPose::ToCsv() const {
  std::ostringstream s;
  s << std::fixed << std::setprecision(3) << name;
  for (double v : joints.jPos) s << "," << v;
  s << "," << tcp.tran.x << "," << tcp.tran.y << "," << tcp.tran.z << "," << tcp.rpy.rx << "," << tcp.rpy.ry << ","
    << tcp.rpy.rz;
  return s.str();
}

bool TaughtPose::FromCsv(const std::string& line, TaughtPose& out) {
  std::stringstream ss(line);
  std::string token;
  if (!std::getline(ss, token, ',') || token.empty()) return false;
  out.name = token;
  double v[12];
  for (double& x : v) {
    if (!std::getline(ss, token, ',')) return false;
    x = std::atof(token.c_str());
  }
  for (int i = 0; i < 6; ++i) out.joints.jPos[i] = v[i];
  out.tcp.tran.x = v[6];
  out.tcp.tran.y = v[7];
  out.tcp.tran.z = v[8];
  out.tcp.rpy.rx = v[9];
  out.tcp.rpy.ry = v[10];
  out.tcp.rpy.rz = v[11];
  return true;
}

void TaughtPose::Print() const {
  std::cout << std::fixed << std::setprecision(3) << "관절 [deg]  : ";
  for (double v : joints.jPos) std::cout << std::setw(10) << v;
  std::cout << "\nTCP 위치 [mm]: x " << tcp.tran.x << ", y " << tcp.tran.y << ", z " << tcp.tran.z
            << "\nTCP 자세 [deg]: rx " << tcp.rpy.rx << ", ry " << tcp.rpy.ry << ", rz " << tcp.rpy.rz << "\n";
}

}  // namespace fr5
