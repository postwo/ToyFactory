<div align="center">

# ToyFactory · 카드 주문 키팅 · 꼬치 조립 물류 로봇

</div>

**프로젝트 기간 · 2026년 10월 17일 ~ 2026년 12월 7일** (팀 hyuma)

> **카드 한 장을 보여 주면, 로봇이 재료를 골라 담고 옮겨서 그림 순서대로 꼬치를 만듭니다.**

FR5 매니퓰레이터와 AgileX LIMO, 뎁스 카메라 인식, 관제 대시보드, Unity 디지털트윈을 ROS 2로 연결한 키팅 · 조립 물류 서비스입니다. 작업자가 대시보드에서 시작을 누르면 FR5가 카드를 읽고 재료를 키트박스에 담고, LIMO가 배송지로 운반하면 FR5가 그림 순서대로 꼬챙이에 꿰는 것을 목표로 합니다.

<table>
<thead>
<tr><th align="center">키팅</th><th align="center">LIMO 운반</th></tr>
</thead>
<tbody><tr><td align="center"><img src="docs/images/kitting.gif" alt="FR5 키팅" width="100%" /></td><td align="center"><img src="docs/images/limo_drive.gif" alt="LIMO 라인 주행" width="100%" /></td></tr></tbody>
<thead>
<tr><th align="center">꼬챙이 꿰기</th><th align="center">디지털트윈 · 카메라 관제</th></tr>
</thead>
<tbody><tr><td align="center"><img src="docs/images/skewer.gif" alt="FR5 꼬챙이 꿰기" width="100%" /></td><td align="center"><img src="docs/images/digital_twin.gif" alt="디지털트윈과 카메라 화면" width="100%" /></td></tr></tbody>
</table>

<p align="center"><a href="https://youtu.be/5moF4mTc9zU">▶ 전체 시연 영상</a></p>

---

<details>
<summary><strong>프로젝트 목차</strong></summary>

- [1. 프로젝트 개요](#1-프로젝트-개요)
- [2. 팀 구성 및 역할](#2-팀-구성-및-역할)
- [3. 운영 시나리오](#3-운영-시나리오)
- [4. 사용자 요구사항](#4-사용자-요구사항)
- [5. 시스템 요구사항](#5-시스템-요구사항)
- [6. 시스템 아키텍처](#6-시스템-아키텍처)
- [7. 로봇 · 하드웨어 구성](#7-로봇--하드웨어-구성)
- [8. 핵심 기술과 문제 해결](#8-핵심-기술과-문제-해결)
- [9. 관제 대시보드](#9-관제-대시보드)
- [10. 측정 결과](#10-측정-결과)
- [11. 현재 한계와 확장 목표](#11-현재-한계와-확장-목표)
- [12. 소스 구성](#12-소스-구성)
- [13. 프로젝트 기술 스택](#13-프로젝트-기술-스택)
- [14. 설치와 실행](#14-설치와-실행)
- [15. 문서](#15-문서)

</details>

## 1. 프로젝트 개요

### 기획 배경

주문마다 담는 물품과 순서가 달라지면, 고정된 동작만 반복하는 설비로는 대응하기 어렵습니다. 물품을 고르고, 다음 공정으로 옮기고, 순서대로 조립하는 일은 서로 다른 장비가 맡게 되는데, 장비 사이의 연결이 끊기면 그 자리를 다시 사람이 메워야 합니다.

그래서 **카드 한 장을 주문서로 삼아, 로봇팔과 이동 로봇이 이어서 일하고 사람은 화면으로 지켜보는 작업 셀**을 만들었습니다.

### 문제 정의

- **주문마다 순서가 다르다** : 담을 물품과 꽂는 순서를 실행할 때 읽어야 합니다.
- **물품 위치가 매번 다르다** : 작업박스 안 재료의 위치와 방향을 카메라로 찾아야 합니다.
- **장비 간 인계가 필요하다** : 로봇팔이 닿지 않는 거리는 이동 로봇이 이어받아야 합니다.
- **mm 단위 정렬이 필요하다** : 재료의 구멍을 가는 꼬챙이에 맞춰 넣어야 합니다.
- **실패를 알아채야 한다** : 놓치거나 어긋난 상태로 다음 동작이 이어지면 안 됩니다.

### 개발 목표

- **카드 주문 인식** : 그림 2개의 물품 5개와 순서를 한 번에 읽습니다.
- **자동 키팅** : 모양(YOLO)과 색으로 재료를 구분해 키트박스에 담습니다.
- **자율 운반** : 라인 주행과 ArUco 마커 정지로 배송지에 도착합니다.
- **순서 조립** : 그림 순서대로 꼬챙이에 꿰고, 두 라운드로 꼬치 2개를 만듭니다.
- **통합 관제** : 대시보드에서 공정 · 카메라 · 이상 상황을 보고 정지 · 재개합니다.
- **디지털트윈** : 실물 FR5 · LIMO의 상태를 Unity 화면에 반영합니다.

## 2. 팀 구성 및 역할

<table>
<thead>
<tr><th align="center">담당자</th><th align="center">담당 파트</th><th align="left">주요 기여</th></tr>
</thead>
<tbody><tr><td align="center"><a href="https://github.com/postwo">postwo</a></td><td align="center">꼬치 조립 · 인식 ·<br>메인 서버 · 음성</td><td align="left">• 손-눈 보정과 과일 위치 인식, 웹캠 기반 꼬챙이 삽입 도구<br>• 메인 서버(FastAPI + rclpy)와 LIMO 연동<br>• 관제 대시보드 영상 화면, 음성 대화(토톡)<br>• MuJoCo 작업 셀 시뮬레이션과 강화학습 준비</td></tr></tbody>
<tbody><tr><td align="center"><a href="https://github.com/dev-learning1">dev-learning1</a></td><td align="center">키팅 · 주행 ·<br>원인 분석</td><td align="left">• 재료 인식과 자동 키팅, 키트박스 칸 위치 보정<br>• LIMO 상태 머신 · 라인 주행 · 마커 정지<br>• FR5 실행 기록과 LLM 원인 분석, 대시보드 분석 화면</td></tr></tbody>
<tbody><tr><td align="center"><a href="https://github.com/jjh94710">jjh94710</a></td><td align="center">디지털트윈 · 패킹</td><td align="left">• Unity 작업 셀과 FR5 · LIMO 모델, ROS 연결<br>• 뚜껑 덮기 · 틈과 기울기 판정<br>• 손동작 · 적재 감지 (초기 시나리오)</td></tr></tbody>
<tbody><tr><td align="center">yuna</td><td align="center">Unity · 공정 화면</td><td align="left">• Unity 씬 배치와 FR5 그리퍼 URDF<br>• 대시보드 공정 진행 · 기록 재현 화면<br>• 패킹 판정 결과 보고</td></tr></tbody>
</table>

## 3. 운영 시나리오

카드 1장에는 꼬챙이 그림이 2개 있고, 그림마다 물품이 5개입니다. 키팅부터 복귀까지를 2라운드 돌아 꼬치 2개를 완성하며, 카드는 시작할 때 한 번만 읽습니다. 아래는 설계 기준의 전체 흐름입니다.

<table>
<thead>
<tr><th align="left">단계</th><th align="left">내용</th></tr>
</thead>
<tbody><tr><td align="left">1. 시작</td><td align="left">작업자가 대시보드의 동작 버튼을 누름</td></tr></tbody>
<tbody><tr><td align="left">2. 카드 인식</td><td align="left">FR5 손목 뎁스 카메라가 그림 2개의 물품과 순서를 저장</td></tr></tbody>
<tbody><tr><td align="left">3. 키팅</td><td align="left">이번 라운드의 물품 5개를 키트박스에 담음</td></tr></tbody>
<tbody><tr><td align="left">4. 패킹</td><td align="left">뚜껑을 덮고 틈 5mm · 기울기 4° 이하인지 확인</td></tr></tbody>
<tbody><tr><td align="left">5. 적재</td><td align="left">박스를 LIMO에 올리고 안전 자세로 물러남</td></tr></tbody>
<tbody><tr><td align="left">6. 주행</td><td align="left">적재 완료 2초 뒤 PID 라인 주행으로 출발</td></tr></tbody>
<tbody><tr><td align="left">7. 도착 정지</td><td align="left">ArUco 마커(ID 2) 앞에서 정지</td></tr></tbody>
<tbody><tr><td align="left">8. 뚜껑 열기</td><td align="left">뚜껑을 거치 자리에 내려놓음</td></tr></tbody>
<tbody><tr><td align="left">9. 물품 인식</td><td align="left">모양과 색으로 구분해 저장한 그림 데이터와 대조</td></tr></tbody>
<tbody><tr><td align="left">10. 꼬챙이 꿰기</td><td align="left">그림 순서대로 꿰고, 하나 꽂을 때마다 다시 인식</td></tr></tbody>
<tbody><tr><td align="left">11. 반납 · 복귀</td><td align="left">빈 박스를 돌려놓으면 2초 뒤 LIMO 복귀</td></tr></tbody>
<tbody><tr><td align="left">12. 2라운드 · 완료</td><td align="left">그림 2로 3~11을 반복하고 완료 음성 출력</td></tr></tbody>
</table>

- **일시정지 · 재개** : 평상시 정지 버튼으로 멈추고, 재개하면 중단된 단계부터 이어서 합니다.
- **비상정지** : 즉시 멈추고, 사람이 해제하면 초기화하여 처음부터 다시 시작합니다.

> 시연 영상에서는 키팅 → LIMO 운반 → 꼬챙이 꿰기 흐름을 보여 줍니다. 뚜껑을 덮고 여는 단계(4 · 8)는 영상에 없습니다.

<p align="center">
  <img src="docs/images/state_machine.png" alt="전체 공정 상태 머신" width="100%" />
</p>

## 4. 사용자 요구사항

<details>
<summary><strong>사용자 요구사항 18개 펼쳐보기</strong></summary>

<table>
<thead>
<tr><th align="left">ID</th><th align="left">사용자 요구사항</th></tr>
</thead>
<tbody><tr><td>UR-001</td><td>작업자는 대시보드의 동작 버튼으로 공정을 시작할 수 있어야 한다.</td></tr></tbody>
<tbody><tr><td>UR-002</td><td>주문 카드를 한 번 읽어 그림 2개의 물품과 꽂는 순서를 저장해야 한다.</td></tr></tbody>
<tbody><tr><td>UR-003</td><td>현재 라운드 그림의 물품 5개를 키트박스에 담아야 한다.</td></tr></tbody>
<tbody><tr><td>UR-004</td><td>키트박스에 뚜껑을 덮고 덮임 상태를 확인해야 한다.</td></tr></tbody>
<tbody><tr><td>UR-005</td><td>키트박스를 LIMO에 싣고 안전 자세로 물러나야 한다.</td></tr></tbody>
<tbody><tr><td>UR-006</td><td>LIMO는 적재 후 자동으로 출발해 라인을 따라 이동해야 한다.</td></tr></tbody>
<tbody><tr><td>UR-007</td><td>LIMO는 배송지 마커 앞의 정해진 위치에 정지해야 한다.</td></tr></tbody>
<tbody><tr><td>UR-008</td><td>LIMO 위 박스의 뚜껑을 열어 지정 위치에 내려놓아야 한다.</td></tr></tbody>
<tbody><tr><td>UR-009</td><td>물품을 모양과 색으로 구분하고 그림 데이터와 대조해야 한다.</td></tr></tbody>
<tbody><tr><td>UR-010</td><td>그림 순서대로 물품을 배정된 꼬챙이에 꿰어야 한다.</td></tr></tbody>
<tbody><tr><td>UR-011</td><td>빈 박스를 반납하고 LIMO는 키팅 구역으로 복귀해야 한다.</td></tr></tbody>
<tbody><tr><td>UR-012</td><td>꼬챙이 2개를 완성하는 2라운드를 수행하고 완료를 알려야 한다.</td></tr></tbody>
<tbody><tr><td>UR-013</td><td>비상정지로 즉시 멈추고, 해제 후에는 처음부터 다시 시작해야 한다.</td></tr></tbody>
<tbody><tr><td>UR-014</td><td>일시정지 · 재개로 중단된 단계부터 이어서 진행해야 한다.</td></tr></tbody>
<tbody><tr><td>UR-015</td><td>LIMO는 경로 위 사람이나 물건을 감지하면 정지하고 알려야 한다.</td></tr></tbody>
<tbody><tr><td>UR-016</td><td>이상이 발생하면 안전하게 멈추고 원인을 알려야 한다.</td></tr></tbody>
<tbody><tr><td>UR-017</td><td>대시보드에서 공정 단계 · 라운드 · 상태를 확인할 수 있어야 한다.</td></tr></tbody>
<tbody><tr><td>UR-018</td><td>진단 정보를 확인하고 기록한 공정을 재현할 수 있어야 한다.</td></tr></tbody>
</table>

</details>

## 5. 시스템 요구사항

기능 43개 · 성능 18개 · 안전 12개 · 데이터 7개를 정의했습니다. 아래는 설계 때 정한 **목표 기준**이며, 실제 측정값은 [10. 측정 결과](#10-측정-결과)에 따로 적었습니다.

<details>
<summary><strong>주요 성능 · 안전 기준 펼쳐보기</strong></summary>

<table>
<thead>
<tr><th align="left">ID</th><th align="left">항목</th><th align="left">기준</th></tr>
</thead>
<tbody><tr><td>SR-P-001</td><td>카드 인식 시간</td><td>촬영 후 2초 이내, 신뢰도 0.8 미만이면 순서 미출력</td></tr></tbody>
<tbody><tr><td>SR-P-004</td><td>패킹</td><td>틈 5mm 이하 · 기울기 4° 이하</td></tr></tbody>
<tbody><tr><td>SR-P-006</td><td>배송지 정지 오차</td><td>0.05m 이내</td></tr></tbody>
<tbody><tr><td>SR-P-009</td><td>물품 종류 인식 정확도</td><td>95% 이상</td></tr></tbody>
<tbody><tr><td>SR-P-010</td><td>물품 위치 오차</td><td>평균 5mm 이하, 최대 10mm 이하</td></tr></tbody>
<tbody><tr><td>SR-P-011</td><td>꼬챙이 꽂기</td><td>순서 100% 일치, 물품당 40초 이내</td></tr></tbody>
<tbody><tr><td>SR-P-014</td><td>비상정지 응답</td><td>0.5초 이내 정지</td></tr></tbody>
<tbody><tr><td>SR-S-006</td><td>카메라 입력 끊김</td><td>1.0초 이내 FR5 정지</td></tr></tbody>
<tbody><tr><td>SR-S-007</td><td>적재 안전</td><td>FR5가 안전 자세에 도달하기 전에는 LIMO 출발 금지</td></tr></tbody>
</table>

</details>

## 6. 시스템 아키텍처

### 전체 시스템

<p align="center">
  <img src="docs/images/system_architecture.png" alt="ToyFactory 전체 시스템 아키텍처" width="90%" />
</p>

### 소프트웨어 구성 (ROS 2 노드)

<p align="center">
  <img src="docs/images/software_architecture.png" alt="ROS 2 노드와 외부 구성요소 관계" width="100%" />
</p>

<details>
<summary><strong>데이터 흐름 · PC 배포 구성</strong></summary>

<p align="center">
  <img src="docs/images/data_flow.png" alt="데이터 흐름" width="90%" />
</p>
<p align="center">
  <img src="docs/images/deployment.png" alt="PC 배포 구성" width="100%" />
</p>

</details>

> 구성도는 12월 2일 설계서 기준입니다.

## 7. 로봇 · 하드웨어 구성

<table>
<thead>
<tr><th align="left">구분</th><th align="left">구성</th></tr>
</thead>
<tbody><tr><td>매니퓰레이터</td><td>FAIRINO FR5 (6축) · DH-Robotics PGEA-100-40 그리퍼</td></tr></tbody>
<tbody><tr><td>손목 카메라</td><td>Intel RealSense D435 (카드 · 재료 인식)</td></tr></tbody>
<tbody><tr><td>보조 카메라</td><td>웹캠 (꼬챙이 삽입 정렬)</td></tr></tbody>
<tbody><tr><td>이동 로봇</td><td>AgileX LIMO · 전방 카메라 (라인 · ArUco 마커)</td></tr></tbody>
<tbody><tr><td>작업 셀</td><td>작업박스, 키트박스, 꼬챙이 2개, 과일 모형 10종, 라인 트랙</td></tr></tbody>
<tbody><tr><td>통신</td><td>ROS 2 Humble, LIMO(도메인 0)와 FR5 · 카메라(도메인 1)를 메인 서버가 연결</td></tr></tbody>
</table>

## 8. 핵심 기술과 문제 해결

<table>
<thead>
<tr><th align="left">과제 · 문제</th><th align="left">적용 기술 · 해결</th><th align="left">효과</th></tr>
</thead>
<tbody><tr><td>카메라 좌표가 실제와 1cm 넘게 어긋남</td><td>ChArUco 보드를 17개 자세에서 찍어 손-눈 재보정</td><td>보드 점 흩어짐 평균 1.13mm</td></tr></tbody>
<tbody><tr><td>내려갈수록 구멍과 꼬챙이가 어긋남</td><td>비스듬한 웹캠의 원근 식을 세워 높은 곳에서 접촉 위치 계산 (C++ <code>servo_tool</code>)</td><td>낮은 높이의 반복 보정 감소</td></tr></tbody>
<tbody><tr><td>손목 D435가 지름 10mm 꼬챙이의 깊이를 못 잼</td><td>깊이 대신 화면에서 막대 위 · 아래 가장자리를 보고 위치 계산</td><td>5회 흔들림 0.3mm 이하</td></tr></tbody>
<tbody><tr><td>잡은 재료를 "놓쳤다"고 판단</td><td>그리퍼 값이 두 번 연속 같아질 때까지 기다린 뒤 판정</td><td>이후 30회 넘는 파지에서 재발 없음</td></tr></tbody>
<tbody><tr><td>조명에 따라 색 판단이 틀림</td><td>시간대별 기준색 추가와 아침 · 밤 보정값 분리</td><td>조명이 바뀌어도 설정으로 대응</td></tr></tbody>
<tbody><tr><td>서버에서 LIMO 토픽이 안 보임</td><td><code>ROS_LOCALHOST_ONLY</code> 설정과 도커 네트워크 충돌 확인</td><td>LIMO 카메라 약 30Hz 수신</td></tr></tbody>
<tbody><tr><td>대시보드 영상이 버벅임</td><td>수신 간격 제한 해제</td><td>7.3fps → 9.4fps</td></tr></tbody>
</table>

관련 기록: [트러블슈팅 문서](docs/troubleshooting) (인프라 · 로봇팔 · 인식 · 키팅 · 상태 · 시뮬레이션)

## 9. 관제 대시보드

> **공정 단계, 카메라 영상, 이상 상황을 한 화면에서 확인하고 말로도 명령합니다.**

<table>
<thead>
<tr><th align="left">화면 · 기능</th><th align="left">내용</th></tr>
</thead>
<tbody><tr><td><strong>공정 진행</strong></td><td>단계 · 라운드 · 경과 시간, 시작 · 정지 · 이어 하기</td></tr></tbody>
<tbody><tr><td><strong>실시간 영상</strong></td><td>FR5 · LIMO · 웹캠 영상, Unity 전체 보기</td></tr></tbody>
<tbody><tr><td><strong>기록 · 재현</strong></td><td>지난 공정의 단계 변화 다시 보기</td></tr></tbody>
<tbody><tr><td><strong>원인 분석</strong></td><td>실행 기록을 LLM(Ollama 등)으로 분석</td></tr></tbody>
<tbody><tr><td><strong>토톡 (음성)</strong></td><td>상태 · 키트박스 질문, 꽂는 순서 변경, 비상 정지 · 시작</td></tr></tbody>
</table>

## 10. 측정 결과

반복 시험 전의 값이 많아 **성공률로 해석하면 안 됩니다.** 측정 조건과 함께 적었습니다.

<table>
<thead>
<tr><th align="left">항목</th><th align="left">결과</th><th align="left">측정 조건</th></tr>
</thead>
<tbody><tr><td>손-눈 보정 오차</td><td>평균 1.13mm (최대 3.09mm)</td><td>ChArUco 보드 17자세. 파지 정확도는 아님</td></tr></tbody>
<tbody><tr><td>웹캠 원근 식 오차</td><td>평균 1.63px (최대 3.59px)</td><td>과거 기록 13점 교차 검증</td></tr></tbody>
<tbody><tr><td>LIMO 카메라 수신</td><td>약 30Hz</td><td>도메인 0 → 1 중계 후 rosbridge</td></tr></tbody>
<tbody><tr><td>대시보드 Unity 영상</td><td>7.3fps → 9.4fps</td><td>15초 동시 구독 비교</td></tr></tbody>
</table>

## 11. 현재 한계와 확장 목표

<table>
<thead>
<tr><th align="left">현재 한계</th><th align="left">다음 목표</th></tr>
</thead>
<tbody><tr><td>2번 꼬챙이 자세와 2라운드 연속 실행은 실물 확인이 부족함</td><td>2라운드 전체 반복 시험</td></tr></tbody>
<tbody><tr><td>인식 · 파지 · 삽입의 반복 측정이 부족함</td><td>과일별 반복 시험으로 성공률 산출</td></tr></tbody>
<tbody><tr><td>조명이 바뀌면 일부 과일을 잘못 인식함</td><td>조명 조건별 학습 데이터 추가</td></tr></tbody>
<tbody><tr><td>키트박스 칸 위치 정확도는 해결 전</td><td>칸 위치 보정값 확정</td></tr></tbody>
<tbody><tr><td>시연에 뚜껑 덮기 · 열기 단계가 빠짐</td><td>패킹 단계를 전체 흐름에 연결</td></tr></tbody>
</table>

## 12. 소스 구성

```text
.
├── dashboard/        # 관제 대시보드 (React + TypeScript + Vite)
├── unity/            # Unity 6 디지털트윈
├── ros/
│   ├── src/          # ROS 2 패키지 — glr_*(서버 · 인식 · 제어), limo_*(주행)
│   ├── manipulator/  # FR5 실물 제어 도구 (C++, Fairino SDK)
│   ├── vision/       # D435 깊이 · 손-눈 보정 · 과일 위치 인식 · 꼬챙이 삽입
│   ├── fr5_bridge/   # 실물 FR5 관절값 → Unity
│   └── sim/          # MuJoCo 시뮬레이션
├── server/           # 중앙 서버 설명, AI 서버
├── analysis/         # 실행 기록 요약 + LLM 원인 분석
├── gesture/          # 손동작 · 적재 감지 (초기 시나리오용)
├── tools/            # 실물 시험 보조 스크립트
└── docs/             # 요구사항 · 설계서 · 트러블슈팅
```

## 13. 프로젝트 기술 스택

### Robot & Middleware

<p>
  <img alt="ROS 2 Humble" src="https://img.shields.io/badge/ROS%202-Humble-22314E?style=for-the-badge&logo=ros&logoColor=white" />
  <img alt="MoveIt 2" src="https://img.shields.io/badge/MoveIt%202-22314E?style=for-the-badge" />
  <img alt="Fairino SDK" src="https://img.shields.io/badge/Fairino%20SDK-555555?style=for-the-badge" />
</p>

### Hardware

<p>
  <img alt="FAIRINO FR5" src="https://img.shields.io/badge/FAIRINO%20FR5-0085CA?style=for-the-badge" />
  <img alt="AgileX LIMO" src="https://img.shields.io/badge/AgileX%20LIMO-0085CA?style=for-the-badge" />
  <img alt="RealSense D435" src="https://img.shields.io/badge/RealSense%20D435-0071C5?style=for-the-badge&logo=intel&logoColor=white" />
</p>

### AI Vision & Voice

<p>
  <img alt="YOLO" src="https://img.shields.io/badge/YOLO-111F68?style=for-the-badge" />
  <img alt="OpenCV" src="https://img.shields.io/badge/OpenCV%20·%20ArUco-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white" />
  <img alt="Ollama" src="https://img.shields.io/badge/Ollama-000000?style=for-the-badge&logo=ollama&logoColor=white" />
</p>

### Application & Simulation

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white" />
  <img alt="C++" src="https://img.shields.io/badge/C%2B%2B-00599C?style=for-the-badge&logo=cplusplus&logoColor=white" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" />
  <img alt="React" src="https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white" />
  <img alt="Unity 6" src="https://img.shields.io/badge/Unity%206-000000?style=for-the-badge&logo=unity&logoColor=white" />
  <img alt="MuJoCo" src="https://img.shields.io/badge/MuJoCo-3B5BA5?style=for-the-badge" />
</p>

## 14. 설치와 실행

**대시보드**

```bash
cd dashboard
npm install
npm run dev        # 개발 서버
npm run test       # 단위 테스트
```

**ROS 2 서버** (Humble, mock 모드로 실제 로봇 없이 시험)

```bash
colcon build --packages-up-to glr_bringup
source install/setup.bash
ros2 launch glr_bringup all.launch.py mock:=true
```

**Unity** : `unity/Packing_MediaPipe`를 Unity 6000.6.0f1로 열고 `Robotics → ROS Settings`에서 ROS2와 서버 주소를 설정합니다.

구성 요소별 자세한 방법은 [`unity/`](unity/README.md) · [`ros/manipulator/`](ros/manipulator/README.md) · [`ros/vision/`](ros/vision/README.md) · [`server/`](server/README.md)의 README를 참고하세요.

## 15. 문서

<table>
<thead>
<tr><th align="left">문서</th><th align="left">내용</th></tr>
</thead>
<tbody><tr><td><a href="docs/README.md">이전 README</a></td><td>작동 흐름과 폴더별 안내</td></tr></tbody>
<tbody><tr><td><a href="docs">요구사항 명세서 · 설계서</a></td><td>사용자 · 시스템 요구사항, 아키텍처 및 소프트웨어 설계서 (docx)</td></tr></tbody>
<tbody><tr><td><a href="docs/dashboard/DASHBOARD_SPEC.md">DASHBOARD_SPEC.md</a></td><td>관제 대시보드 구현 명세</td></tr></tbody>
<tbody><tr><td><a href="docs/troubleshooting">troubleshooting/</a></td><td>영역별 문제 · 원인 · 해결 기록</td></tr></tbody>
<tbody><tr><td><a href="CONVENTIONS.md">CONVENTIONS.md</a> · <a href="COMMIT_RULES.md">COMMIT_RULES.md</a></td><td>코드 컨벤션과 커밋 규칙</td></tr></tbody>
</table>
