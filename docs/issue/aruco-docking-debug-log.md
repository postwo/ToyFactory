# ArUco 마커 도킹 디버깅 기록 (2026-11-16)

> `limo_station` + `limo_state_machine`의 "마커 인식 후 도킹 정지" 기능을 실제 로봇에서
> 테스트하면서 겪은 문제와 수정 내역이다. 같은 폴더의 스크린샷(`stop_arcomarker.png`)과
> `/station` 토픽 실측 로그를 근거로 남긴다.

---

## 0. 배경

트랙이 짧고 일직선이라, 출발선에서부터 도착지의 ArUco 마커(`DICT_4X4_50`, ID=4)가 카메라에
보인다. 최초 구현은 "마커가 `found:true`이고 `marker_id`가 목표와 같으면 도착"으로만
판정했는데, 이 조건은 출발 직후에도 이미 참이 되어 몇 걸음 못 가고 바로 멈추는 문제가 있었다.

---

## 1. 거리(y) 8cm 임계값 추가 → 그래도 충돌

**수정**: `StationMarker.y`(solvePnP로 구한 마커-LIMO 거리, m)가 `docking_distance_m`
(0.08) 이내일 때만 도착으로 판정하도록 변경.

**증상**: 실주행 테스트에서 이 조건이 한 번도 트리거되지 않고 그대로 마커와 충돌함.
`state_machine_node` 콘솔 로그에 `도착 마커 인식 — 정지` 줄이 전혀 없었고, 사용자가 수동으로
`/start_drive false`를 보내 멈춰야 했다.

**원인(추정)**: solvePnP 기반 거리 추정이 근접 거리에서 부정확하거나, 코너 검출 자체가
가까운 거리에서 불안정해져 임계값에 도달하기 전에 충돌한 것으로 보임. 캘리브레이션에
의존하지 않는 다른 신호가 필요하다고 판단.

---

## 2. 화면 내 마커 크기 비율(`size_ratio`) 도입

캘리브레이션과 무관하게, "마커가 카메라에 이 정도 크기로 보이면 가깝다"는 신호를 직접
쓰기로 함.

**구현** (`limo_msgs/msg/StationMarker.msg`에 `size_ratio` 필드 추가,
`limo_station/src/station_node.cpp`에서 계산):

```cpp
double side_sum_px = 0.0;
for (size_t i = 0; i < 4; ++i) {
  side_sum_px += cv::norm(corners[idx][i] - corners[idx][(i + 1) % 4]);
}
const float size_ratio = (side_sum_px / 4.0) / image.cols;  // 마커 평균 변 길이 / 이미지 가로폭
```

**임계값 실측**: 충돌 직전 상황을 캡처한 `stop_arcomarker.png`를 픽셀 단위로 분석
(`cv2.minAreaRect`로 마커 윤곽의 변 길이 측정). 마커 변 평균 길이 ≈ 414px, 비디오 프레임
가로폭 ≈ 814px → `size_ratio ≈ 0.51`. 이 값을 근거로 `docking_marker_size_ratio` 초기값을
**0.5**로 설정.

---

## 3. 그래도 충돌 + 마커 근처에서만 반복되는 우회전

0.5 임계값을 넣은 뒤에도 두 가지 문제가 다시 나왔다.

### 3-1. 마커 근처에서 자꾸 우회전 (충돌 후에도 재현)

**증상**: 자율주행 중 마커에 부딪힐 때쯤 로봇이 매번 오른쪽으로 꺾어 트랙을 이탈함. 처음엔
이번 세션에서 수정한 `state_machine_node.cpp` 탓으로 의심했으나, 조향 계산 코드
(`control_loop()`의 line-following 분기)는 전혀 건드리지 않았고, 충돌 테스트의 콘솔 로그에도
`line_error 입력 끊김`/`도착 마커 인식` 등 상태 전이 로그가 전혀 없어 `line_error`를 그대로
믿고 주행한 것으로 확인됨 — 원인은 `limo_state_machine`이 아니라 `limo_line_tracer` 쪽.

**원인(추정)**: `limo_line_tracer`의 라인 검출 ROI(화면 하단 고정 영역, `roi_y_l=350~roi_y_h=480`)는
밝기(L)만으로 검은색을 테이프로 판정한다(2026-11-15 흑색 테이프 재조정 당시 결정). 로봇이
마커에 가까워질수록 마커의 검은 사각형이 화면 위쪽으로 이동하며 ROI 상단 경계를 스치는
순간이 생기는데, 이때 마커의 검은 면 일부가 ROI 안에 걸리면 테이프로 오인되어 중심이 마커
쪽(오른쪽)으로 쏠린다. 디버그 이미지(`/tmp/grab_line_debug.py`로 캡처, 로봇 정지 지점에서 확인)에서는
이미 마커가 ROI 위로 완전히 벗어나 `NOT FOUND`가 정상적으로 찍혀, "마커가 ROI 경계를 지나가는
짧은 전이 구간"에서만 발생하는 문제라는 추정과 일치한다(그 전이 순간 자체를 직접 캡처하지는 못함 — **추정**).

### 3-2. 실주행에서는 size_ratio 0.5에 도달하기 전에 멈춰야 하는 상황 발생

**증상**: `/station`을 실시간으로 echo하며 자율주행을 재현한 결과, 충돌을 피하려 사용자가
개입한 시점의 `size_ratio` 최댓값은 **0.478**(거리 15.8cm)이었다 — 0.5에 도달하지 못함.
반면 로봇을 손으로 천천히 밀어 접근시킨 정적 테스트에서는 `size_ratio 0.58`(13.2cm)까지도
문제없이 검출되었고, `size_ratio 0.674`(11.6cm)에서야 검출이 영구적으로 끊겼다.

**해석**: 정적(손으로 미는) 접근과 실주행 접근의 검출 여유가 다르다 — 실주행 중에는 약간의
조향 오차나 진동 때문에 같은 물리적 거리에서도 마커가 화면에서 덜 크게/덜 안정적으로
보일 수 있다. 결과적으로 0.5는 실주행 조건에서는 여유가 부족한 값이었다.

**수정**: `docking_marker_size_ratio`를 **0.5 → 0.4**로 낮춤.

---

## 4. 최종 수정: 근접 구간에서 line_error를 버리고 ArUco 비주얼 서보잉으로 전환

3-1의 "마커 근접 시 line_tracer 오염" 문제는 임계값 조정만으로는 해결되지 않는 구조적
문제라, line_error 의존 자체를 줄이기로 했다.

**1차안(기각)**: 마커가 화면의 `docking_approach_size_ratio`(0.25) 이상 보이면 조향을 0으로
고정하고 그냥 직진만 시킴. → 사용자 피드백: "ArUco를 쓰는 이유가 없어진다" — 단순 직진이
아니라 마커 위치로 실제 정렬을 해야 함.

**최종안**: 같은 구간에서 `StationMarker.x`(마커 기준 좌우 오프셋)와 `.yaw`(마커 기준 회전)로
직접 정렬하는 비주얼 서보잉으로 변경 (`limo_state_machine/src/state_machine_node.cpp`):

```cpp
double angular =
  docking_steering_sign_x_   * docking_steering_gain_x_   * last_station_.x +
  docking_steering_sign_yaw_ * docking_steering_gain_yaw_ * last_station_.yaw;
angular = std::clamp(angular, -docking_max_angular_speed_, docking_max_angular_speed_);
```

`station_node.cpp`에 "x/yaw 축 정의는 정밀 제어용으로 실측 검증된 적 없음"이라는 기존 주석이
있어, 부호를 `docking_steering_sign_x`/`docking_steering_sign_yaw` 파라미터로 분리해
재빌드 없이 뒤집을 수 있게 했다(기존 `steering_sign`과 같은 패턴).

### 검증: 일부러 옆으로 틀어 출발 → 수렴 확인 (2026-11-16, `/station` 실측)

`docking_steering_sign_x=1.0`, `docking_steering_sign_yaw=1.0` 기본값으로, 로봇을 마커
정면이 아니라 옆으로 틀어서 출발시키고 접근 구간(`size_ratio≥0.25`) 전체를 `/station` echo로
기록:

| 시점 | `size_ratio` | `x`(m) | yaw 정렬 오차\*(rad) |
|---|---|---|---|
| 접근 구간 진입 | 0.251 | 0.014 | 0.127 (~7.3°) |
| 접근 구간 끝(캡처 종료) | 0.392 | 0.0065 | 0.004 (~0.23°) |

\* yaw 정렬 오차 = `π − |yaw|` — 이 노드 좌표계에서는 마커를 정면으로 볼 때 `yaw ≈ ±π`이므로,
`π`에서 얼마나 벗어났는지가 실제 회전 오차다.

`x`와 yaw 오차가 접근하는 내내 **단조 감소**해 거의 0까지 수렴했다 — 부호가 반대였다면
오차가 커지거나 발산했을 것이므로, 현재 부호(둘 다 `1.0`)가 맞다고 확인함. 이 기본값은
뒤집을 필요 없음.

---

작성자: dev-learning1
