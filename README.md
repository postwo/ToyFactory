<div align="center">

# ToyFactory · 카드 주문 키팅 · 꼬치 조립 물류 로봇

</div>

**프로젝트 기간 · 2026년 11월 18일 ~ 2026년 12월 7일** (팀 hyuma)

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
- [8. 시퀀스 다이어그램](#8-시퀀스-다이어그램)
- [9. 핵심 기술과 문제 해결](#9-핵심-기술과-문제-해결)
- [10. 관제 대시보드](#10-관제-대시보드)
- [11. 측정 결과](#11-측정-결과)
- [12. 현재 한계와 확장 목표](#12-현재-한계와-확장-목표)
- [13. 타임라인](#13-타임라인)
- [14. 소스 구성](#14-소스-구성)
- [15. 프로젝트 기술 스택](#15-프로젝트-기술-스택)
- [16. 설치와 실행](#16-설치와-실행)
- [17. 문서](#17-문서)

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

### 운영 환경

<table>
<thead>
<tr><th align="left">항목</th><th align="left">내용</th></tr>
</thead>
<tbody><tr><td align="left">작업 공간</td><td align="left">실내 작업대 셀 (FR5 · 작업박스 · 꼬챙이 2개)과 LIMO 라인 트랙</td></tr></tbody>
<tbody><tr><td align="left">사용자</td><td align="left">작업자 1명이 대시보드로 시작 · 관제하고, 옆에서 비상정지 버튼을 들고 지켜봄</td></tr></tbody>
<tbody><tr><td align="left">주문</td><td align="left">그림 카드 1장 (꼬치 2개, 꼬치마다 과일 5개)</td></tr></tbody>
<tbody><tr><td align="left">통신</td><td align="left">ROS 2 Humble · LIMO는 Wi-Fi(도메인 0), 제어 PC 쪽은 도메인 1</td></tr></tbody>
<tbody><tr><td align="left">제약</td><td align="left">조명에 따라 색 판정이 달라지며, 작업박스 · 막대 위치를 옮기면 다시 맞춰야 함</td></tr></tbody>
</table>

## 2. 팀 구성 및 역할

<table>
<thead>
<tr><th align="center">담⁠당⁠자</th><th align="center">담당 파트</th><th align="left">주요 기여</th></tr>
</thead>
<tbody><tr><td align="center"><a href="https://github.com/postwo">최⁠치⁠언</a></td><td align="center">로봇팔 · 인식 ·<br>서버 통합 · 관제 ·<br>디지털트윈 · 음성</td><td align="left">• <strong>로봇팔 제어</strong> : FR5 자세 저장 · 이동 · 집기 · 놓기 · 꼬챙이 삽입 도구(C++), 웹캠 원근 보정 삽입<br>• <strong>인식</strong> : 손-눈 보정(ChArUco), 과일 10종 YOLO 학습과 색 검증, 구멍 방향 · 카드 순서 인식<br>• <strong>서버 · 통합</strong> : 메인 서버(FastAPI + rclpy), 두 ROS 도메인 연결, 주문 상태 머신, 키팅 → LIMO → 꼬치 실행 흐름<br>• <strong>관제 대시보드</strong> : React 관제 화면 첫 구축, FR5 · LIMO · Unity · 웹캠 영상, 정지 · 이어 하기<br>• <strong>음성</strong> : 음성 인식 · 해석 · 합성 API와 토톡 (상태 질문, 순서 변경, 비상 정지)<br>• <strong>디지털트윈</strong> : 카메라 영상 송신, 공장 홀 · 운반 로봇, FR5 자세 · 그리퍼 동기화<br>• <strong>시뮬레이션 · 학습</strong> : MuJoCo 작업 셀, 모방학습 · PPO 꼬치 꿰기 학습 환경<br>• <strong>기타</strong> : 협업 · 커밋 규칙 문서, 트러블슈팅 기록, 초기 시나리오의 손동작 인식</td></tr></tbody>
<tbody><tr><td align="center"><a href="https://github.com/dev-learning1">도⁠희⁠정</a></td><td align="center">키팅 · 주행 ·<br>원인 분석</td><td align="left">• 재료 인식과 자동 키팅, 키트박스 칸 위치 보정<br>• LIMO 상태 머신 · 라인 주행 · 마커 정지<br>• FR5 실행 기록과 LLM 원인 분석, 대시보드 분석 화면</td></tr></tbody>
<tbody><tr><td align="center"><a href="https://github.com/jjh94710">정⁠지⁠훈</a></td><td align="center">디지털트윈 · 패킹</td><td align="left">• Unity 작업 셀과 FR5 · LIMO 모델, ROS 연결<br>• 뚜껑 덮기 · 틈과 기울기 판정<br>• 손동작 · 적재 감지 (초기 시나리오)</td></tr></tbody>
<tbody><tr><td align="center">강⁠유⁠나</td><td align="center">Unity · 공정 화면</td><td align="left">• Unity 씬 배치와 FR5 그리퍼 URDF<br>• 대시보드 공정 진행 · 기록 재현 화면<br>• 패킹 판정 결과 보고</td></tr></tbody>
</table>

## 3. 운영 시나리오

카드 1장에는 꼬챙이 그림이 2개 있고, 그림마다 과일이 5개입니다. [시작] 한 번에 키팅부터 복귀까지를 2라운드 돌아 꼬치 2개를 만드는 흐름이며, 카드는 시작할 때 한 번만 읽습니다.

### Scenario 1. 시작과 키팅

1. 작업자가 대시보드에서 **[시작]** 을 누르면 공정 실행기가 키팅 스크립트를 띄운다.
2. FR5 손목 카메라가 **카드를 읽어** 꼬치 2개의 과일 순서를 저장한다.
3. 작업박스에서 **모양(YOLO)과 색**으로 과일을 찾아 위치와 방향을 계산한다.
4. 과일 5개를 **LIMO 위 키트박스 칸**에 차례로 넣고, 실패하면 그 자리에서 멈춘다.

### Scenario 2. LIMO 운반

1. FR5가 벽을 돌아 **LIMO 길 밖으로 비켜선다.**
2. 메인 서버는 **팔이 비켰다는 알림을 받은 뒤에만** LIMO를 출발시킨다.
3. LIMO가 라인을 따라 주행해 **ArUco 마커 앞에 정차**한다.
4. 정차가 확인되면 서버가 **꼬치 작업 시작 신호**를 보낸다.

### Scenario 3. 꼬챙이 꿰기와 복귀

1. LIMO 위 과일의 **위치와 구멍 방향**을 다시 인식한다.
2. 과일을 집어 꼬챙이 위로 옮기고 **웹캠으로 정렬을 맞춘다.**
3. 단계별로 내려가 **카드 순서대로** 꿰고, 막대가 밀리면 멈춘다.
4. 5개를 마치면 **LIMO가 후진 복귀**하고, 2번 꼬챙이로 라운드를 한 번 더 돈다.

### Scenario 4. 일시정지와 비상정지

1. **"정지" · "재개"** 는 토톡(음성)으로 말하며, 멈춘 단계부터 이어서 한다.
2. **[비상 정지]** 를 누르면 메인 서버가 FR5 쪽과 LIMO에 모두 정지를 보낸다.
3. 작업자가 원인을 확인하고 **[원인 확인 후 리셋]** 을 눌러야 다시 시작할 수 있다.
4. 소프트웨어 정지이므로 위험할 때는 **물리 비상정지 버튼**이 우선이다.

<table>
<thead>
<tr><th align="center">키팅</th><th align="center">LIMO 운반</th><th align="center">꼬챙이 꿰기</th><th align="center">꼬치 완성 직전</th></tr>
</thead>
<tbody><tr><td align="center"><img src="docs/images/scenes/kitting.jpg" alt="키팅" width="100%" /></td><td align="center"><img src="docs/images/scenes/limo.jpg" alt="LIMO 운반" width="100%" /></td><td align="center"><img src="docs/images/scenes/skewering.jpg" alt="꼬챙이 꿰기" width="100%" /></td><td align="center"><img src="docs/images/scenes/finished.jpg" alt="꼬치 완성 직전" width="100%" /></td></tr></tbody>
</table>

> 패킹(뚜껑 덮기 · 열기)은 설계에는 있지만 현재 실행 흐름에서는 뺐습니다.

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

기능 43개 · 성능 18개 · 안전 12개 · 데이터 7개를 정의했습니다. 아래는 설계 때 정한 **목표 기준**이며, 실제 측정값은 [11. 측정 결과](#11-측정-결과)에 따로 적었습니다.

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

### 하드웨어 아키텍처

<p align="center">
  <img src="docs/images/hardware_architecture.png" alt="ToyFactory 하드웨어 아키텍처" width="100%" />
</p>

### 소프트웨어 아키텍처

<p align="center">
  <img src="docs/images/software_architecture.png" alt="ToyFactory 소프트웨어 아키텍처" width="100%" />
</p>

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

## 8. 시퀀스 다이어그램

<details>
<summary><strong>Scenario 1. 시작과 키팅</strong></summary>

<p align="center">
  <img src="docs/images/sequence/scenario1_kitting.png" alt="시작과 키팅 시퀀스 다이어그램" width="100%" />
</p>

</details>

<details>
<summary><strong>Scenario 2. LIMO 운반</strong></summary>

<p align="center">
  <img src="docs/images/sequence/scenario2_transport.png" alt="LIMO 운반 시퀀스 다이어그램" width="100%" />
</p>

</details>

<details>
<summary><strong>Scenario 3. 꼬챙이 꿰기와 복귀</strong></summary>

<p align="center">
  <img src="docs/images/sequence/scenario3_skewer.png" alt="꼬챙이 꿰기와 복귀 시퀀스 다이어그램" width="100%" />
</p>

</details>

<details>
<summary><strong>Scenario 4. 일시정지와 비상정지</strong></summary>

<p align="center">
  <img src="docs/images/sequence/scenario4_stop.png" alt="일시정지와 비상정지 시퀀스 다이어그램" width="100%" />
</p>

</details>

## 9. 핵심 기술과 문제 해결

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

## 10. 관제 대시보드

> **FR5 키팅 · 조립과 LIMO 운반을 한 화면에서 관제합니다.** 실시간 관제 · 디지털트윈 · 비전 인식 · 음성/자연어 명령 · LLM 실패 원인 분석

대시보드는 **실시간 관제 / AI 대화 · 토톡 / LLM 분석** 3개 탭으로 구성됩니다. 상단 스테퍼에는 10단계 공정(시작 → 카드 인식 → 키팅 → 적재 → 자동 주행 → 도착 정지 → 물품 인식 → 조립 → 반납 · 복귀 → 완료) 중 현재 단계가 실시간으로 표시됩니다.

<table>
<thead>
<tr><th align="left">화면 · 기능</th><th align="left">내용</th></tr>
</thead>
<tbody><tr><td><strong>실시간 관제</strong></td><td>Unity 디지털트윈 · 주문 카드 · 키트박스 · 카메라 3대(FR5 · 랩뷰 · LIMO)를 한 화면에, 경과 시간 · 연결 상태 · 비상 정지</td></tr></tbody>
<tbody><tr><td><strong>비전 인식</strong></td><td>FR5 카메라에 과일 블록 10종의 이름 · 좌표를 실시간 오버레이</td></tr></tbody>
<tbody><tr><td><strong>모니터링</strong></td><td>FR5 / LIMO / Event 단계별 타임라인, ROS 토픽 수신 상태, 상태 전이 로그</td></tr></tbody>
<tbody><tr><td><strong>실패 감지</strong></td><td>멈춘 단계를 빨간색으로 표시, 종료 코드 경고 배너와 복구 절차 안내</td></tr></tbody>
<tbody><tr><td><strong>AI 대화 · 토톡</strong></td><td>글자 · 음성(Whisper) 명령을 의도로 분류해 상태 응답 · 명령 실행</td></tr></tbody>
<tbody><tr><td><strong>LLM 분석</strong></td><td>실패 실행의 로그 · 증거 사진을 Ollama(qwen2.5:7b-instruct)로 분석, 필요 시 Claude Code 2차 분석</td></tr></tbody>
</table>

<details>
<summary><strong>실시간 관제</strong></summary>

<table>
<thead>
<tr><th align="center">주문 카드 인식 → 작업 시작</th><th align="center">키팅 진행 + 비전 인식</th></tr>
</thead>
<tbody><tr><td align="center"><img src="docs/images/dashboard/01_realtime_card.png" alt="주문 카드 인식 화면" width="100%" /></td><td align="center"><img src="docs/images/dashboard/02_realtime_kitting.png" alt="키팅 진행 화면" width="100%" /></td></tr></tbody>
<thead>
<tr><th align="center">FR5 비전 인식 (작업박스 스캔)</th><th align="center">키트박스 완성 (5/5)</th></tr>
</thead>
<tbody><tr><td align="center"><img src="docs/images/dashboard/03_fr5_vision.png" alt="FR5 카메라 과일 10종 인식" width="100%" /></td><td align="center"><img src="docs/images/dashboard/04_kitbox_done.png" alt="키트박스 완성 화면" width="100%" /></td></tr></tbody>
</table>

- 화면을 **Unity 디지털트윈 / 주문 카드 / 키트박스 / 카메라 3대**로 나눠 실제 로봇과 가상 로봇의 상태를 함께 확인합니다. 디지털트윈의 로봇팔은 실제 FR5 관절 값을 받아 같은 자세로 움직입니다.
- FR5가 주문 카드를 읽으면 꼬치 1 · 2에 들어갈 과일 10종(딸기 · 용과 · 스타프루트 · 파인애플 · 포도 / 레몬 · 키위 · 수박 · 오렌지 · 블루베리)이 카드로 표시됩니다.
- 작업박스 스캔 시 과일 블록마다 **이름과 좌표**를 띄우고, 인식 상태를 원 색상(초록/노랑)으로 구분합니다. 상단에는 스캔 모드와 인식 개수(`scan_workbox_r 재료 10개`)가 나옵니다.
- 키팅 중에는 지금 집는 과일이 주문 카드에서 강조되고 키트박스 진행률(1/5 → 5/5)이 갱신됩니다. 다섯 개가 모두 담기면 키트박스가 **완성**으로 바뀌고 LIMO 운반 단계로 넘어갑니다.

</details>

<details>
<summary><strong>타임라인 · 토픽 모니터링 · 상태 로그</strong></summary>

<p align="center"><img src="docs/images/dashboard/05_timeline_topics_log.png" alt="타임라인, 토픽 수신 상태, 상태 전이 로그" width="90%" /></p>

- **단계별 타임라인** — FR5 / LIMO / Event 트랙별로 단계마다 걸린 시간을 막대로 보여 줘 병목 구간을 바로 찾을 수 있습니다.
- **데이터 수신 상태** — `/operator_command`, `/perception/detections`, `/line_error`, `/station`, `/arm_status`, `/fr5/joint_states`, `/fr5/gripper_position`, `/odometry/filtered` 등 토픽별 마지막 수신 시간과 정상 여부를 표시합니다.
- **상태 전이 로그** — `CARD_PARSED`, `ITEM_PACKED`, `ESTOP_BUTTON`, `TWIN_STALE`, `RUN_STOPPED` 같은 이벤트를 시간순으로 남겨 문제 상황을 추적합니다.

</details>

<details>
<summary><strong>실패 감지 · AI 대화(토톡)</strong></summary>

<table>
<thead>
<tr><th align="center">실패 감지 · 알림</th><th align="center">AI 대화 · 토톡 (음성/자연어 명령)</th></tr>
</thead>
<tbody><tr><td align="center"><img src="docs/images/dashboard/06_failure_alert.png" alt="실패 감지 알림 배너" width="100%" /></td><td align="center"><img src="docs/images/dashboard/07_ai_chat_totok.png" alt="AI 대화 토톡 화면" width="100%" /></td></tr></tbody>
</table>

- 공정이 멈추면 해당 단계가 스테퍼에서 **빨간색**으로 바뀌고 종료 코드와 함께 경고 배너가 뜹니다. 원인 확인 → 물품 · 작업대 정리 → 재시작 순서의 복구 절차를 화면에서 안내하고, 실패한 실행은 로그로 저장돼 LLM 분석에 쓰입니다.
- 토톡은 글자나 음성(Whisper) 입력을 **입력 → AI 해석 → 응답 · 실행 → 확인 → 적용** 순서로 처리합니다. "지금 어디까지 진행됐어?"는 `status()`로 분류해 공정 상태를 답하고, 이해하지 못한 발화는 `unknown()`으로 처리해 다시 묻습니다. 오른쪽에는 확인 대기 요청 · 현재 주문 · 처리 로그(의도 · 응답 시간)가 표시됩니다.

</details>

<details>
<summary><strong>LLM 실패 원인 분석</strong></summary>

<table>
<thead>
<tr><th align="center">로컬 LLM(Ollama) 분석</th><th align="center">Claude Code 2차 분석</th></tr>
</thead>
<tbody><tr><td align="center"><img src="docs/images/dashboard/08_llm_ollama.png" alt="Ollama 실패 원인 분석" width="100%" /></td><td align="center"><img src="docs/images/dashboard/09_llm_claude_code.png" alt="Claude Code 2차 분석" width="100%" /></td></tr></tbody>
</table>

- 실패한 실행마다 로그 요약 · 실패 단계 · 증거 사진(해당 시점 카메라 캡처)을 묶어 LLM에 전달하고, 작업자 메모도 분석 근거로 사용합니다.
- `FACE_MISJUDGED`, `VISION_LOW_CONFIDENCE`처럼 **원인 후보를 확신도와 함께** 제시하고 권장 확인 방법까지 출력합니다.
- 기본은 로컬 Ollama로 분석하고, 같은 실패가 반복되거나 확신도가 낮으면 **Claude Code로 2차 분석**합니다. 예를 들어 비상 정지로 멈춘 실행에 대해 `OPERATOR_STOP_UNKNOWN`, `PATH_COLLISION` 후보와 재현 조건 확인 방법을 제안합니다.

</details>

## 11. 측정 결과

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

## 12. 현재 한계와 확장 목표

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

## 13. 타임라인

<table>
<thead>
<tr><th align="left">기간 (2026)</th><th align="left">주요 진행</th></tr>
</thead>
<tbody><tr><td align="left">10/17 ~ 11/10</td><td align="left">저장소 · 패키지 구조 설계, 손동작 인식 초기 시나리오, 주행 기록 LLM 분석</td></tr></tbody>
<tbody><tr><td align="left">11/11 ~ 11/20</td><td align="left">키팅 · 꼬챙이 방식으로 계획 개정, 부품 치수 실측, Unity · 대시보드 구성</td></tr></tbody>
<tbody><tr><td align="left">11/21 ~ 11/27</td><td align="left">FR5 실물 제어 도구, LIMO 라인 주행, 실물 FR5 · LIMO와 Unity 연동</td></tr></tbody>
<tbody><tr><td align="left">11/28 ~ 12/01</td><td align="left">자동 키팅, 실행 기록, 대시보드와 서버 명령 · 상태 연결</td></tr></tbody>
<tbody><tr><td align="left">12/02 ~ 12/07</td><td align="left">웹캠 꼬챙이 삽입, 키팅 → LIMO → 꼬치 통합, 2라운드 · 음성 명령</td></tr></tbody>
</table>

## 14. 소스 구성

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
└── docs/             # 요구사항 · 설계서 · 트러블슈팅 · 구성도(diagrams/build.py)
```

## 15. 프로젝트 기술 스택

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

## 16. 설치와 실행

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

## 17. 문서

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
