# 손동작 인식 (계획안 1단계)

웹캠으로 손 펴기, 주먹, OK 사인, 엄지 척, 옆 가리키기, 샤카를 실시간으로 구분하고, 10프레임 다수결로 확정해 명령을 냅니다.

MediaPipe 자체는 학습하지 않습니다. 미리 학습된 `hand_landmarker.task`가 손 관절 21개의 3D 좌표를 뽑고,
**우리가 학습하는 것은 그 좌표를 손동작으로 분류하는 랜덤 포레스트**입니다.

```
웹캠 → MediaPipe(관절 21개) → One Euro 필터 → 특징값 87개 → 랜덤 포레스트 → 다수결 확정 → 명령
       (학습 안 함)            (떨림 제거)     (손 모양만)     (우리가 학습)    (10중 7)     START/STOP/...
```

---

## 한눈에 보는 순서

```bash
cd /home/coc/Final/gesture
source .venv/bin/activate        # ① 터미널을 열 때마다 한 번

python collect_data.py           # ② 데이터 수집 (약 1시간)
python train_model.py            # ③ 학습 (1분)
python realtime_test.py          # ④ 실시간 확인
```

②~④를 반복합니다. ④에서 자주 틀리는 동작은 ②에서 더 모은 뒤 ③을 다시 실행합니다.

---

## 0. 설치 (이 PC는 완료됨)

Ubuntu 22.04, Python 3.10에서 확인했습니다. 다른 PC에서는:

```bash
cd gesture
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
mkdir -p models
curl -L -o models/hand_landmarker.task \
  https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task
python -m pytest -q tests        # 40 passed 가 나오면 설치 정상
```

주의:
- `opencv-python`을 따로 설치하지 마세요. MediaPipe가 `opencv-contrib-python`을 함께 설치합니다.
- MediaPipe 1.x에는 `mp.solutions`가 없습니다. 이 코드는 Tasks API를 씁니다.
- MediaPipe는 Python 3.9 이상이 필요합니다. ROS 1 Noetic(Ubuntu 20.04, Python 3.8) PC에는 그대로 설치되지 않습니다.

---

## 1. 데이터 수집

```bash
python collect_data.py                 # 기본 웹캠
python collect_data.py --camera 1      # 웹캠이 안 열리면 번호 변경
python collect_data.py --count 150     # 한 번에 150프레임
```

| 키 | 라벨 | 손 모양 |
| --- | --- | --- |
| o | OPEN | 손 펴기: 자동 반복 시작·재출발, 하역 완료 |
| f | CLOSED | 주먹: 두 모드 공통 정지, 하역 시작 |
| k | OK_SIGN | OK 사인: 2초 유지 시 모드 전환 |
| t | THUMB_UP | 엄지 척: 수동 전진 |
| p | POINT_SIDE | 검지로 옆 가리키기: 수동 좌·우회전. 왼쪽·오른쪽 모두 이 키로 |
| s | SHAKA | 샤카(엄지와 새끼만 펴기): 수동 제자리 회전 |
| x | OTHER | 그 밖의 손 모양: 손가락 1~4개 세우기, 반쯤 쥔 손, 손등, 전환 중인 어정쩡한 모양. **엄지 척·OK·샤카는 넣지 않기** |
| q | | 종료 (창의 X 버튼, Ctrl+C도 됨) |

**하는 법**
1. 손을 카메라 앞에 들고 해당 키를 누릅니다.
2. 화면에 `ready... 2.0s`가 나오는 동안 손 모양을 만듭니다.
3. `REC 0/100`이 빨간색으로 올라가는 동안 손 모양을 유지하면서 **조금씩 움직입니다** (각도, 거리).
4. 100개가 차면 터미널에 `session N: OPEN 100개 저장`이 나옵니다.

**몇 번 해야 하나**: 라벨마다 **최소 3번, 권장 4~5번** (= 400~500개). 화면 오른쪽 숫자가 3회차 이상이면
초록색이 됩니다. 한 번 누를 때마다 조건을 바꾸세요. 학습할 때 이 회차 단위로 시험하므로, 매번 같은 조건이면
시험 점수가 의미가 없습니다.

| 회차 | 손 | 거리 | 방향 |
| --- | --- | --- | --- |
| 1 | 오른손 | 가까이 | 정면 |
| 2 | 왼손 | 가까이 | 약간 기울임 |
| 3 | 오른손 | 멀리 | 손등 쪽 |
| 4 | 왼손 | 멀리 | 정면 |
| 5 | 다른 사람 | 중간 | 자유 |

라벨별 요령:
- **CLOSED**: 실제로 상자를 쥔 손도 1~2회차 섞기 (하역 동작에 씀)
- **OTHER**: 손가락 1~4개 세우기, 반쯤 쥔 손, 손등, 전환 중인 어정쩡한 모양처럼 명령이 아닌 모양을 골고루. 이게 있어야
  엉뚱한 손 모양에 로봇이 반응하지 않음
- **POINT_SIDE**: 왼쪽 가리키기와 오른쪽 가리키기를 회차마다 번갈아 수집. 검지를 위로 세운 모양은 OTHER
- **THUMB_UP**: 엄지를 위로 세운 모양만. 엄지를 옆으로 둔 주먹은 OTHER
- **OK_SIGN / SHAKA / OPEN**: 손가락 모양을 확실히 만들고 여러 각도로

데이터는 `data/gestures.csv`에 이어서 쌓입니다. 프로그램을 껐다 켜도 이어집니다. 처음부터 다시 하려면
`rm data/gestures.csv`. 중간에 강제 종료해도 그때까지 모은 것은 저장됩니다.

---

## 2. 학습

```bash
python train_model.py                  # 기본 (약 1분)
python train_model.py --tune           # 하이퍼파라미터 자동 탐색 (몇 분). 데이터를 다 모은 뒤 마지막에 한 번
python train_model.py --augment 0      # 데이터 증강 끄기 (비교용)
```

**출력 읽는 법**

```
라벨별 데이터 (프레임 수 / 수집 회차 수)
  OPEN         400 / 4                   ← 회차가 3 미만이면 "<- 회차 3번 이상 필요"
회차 단위 4-fold 교차 검증 (정확도 0.97)   ← 학습에 안 쓴 회차로 시험한 점수
              precision    recall
        OPEN      0.990     0.985        ← 0.93 이상이 목표
혼동 행렬 (행 = 정답, 열 = 예측)          ← 대각선 밖의 숫자 = 틀린 개수
[경고] CLOSED를 OPEN로 3번 예측           ← 이게 나오면 데이터 보강 필요
저장: models/gesture_rf.joblib
```

**점수가 낮을 때**
- 특정 라벨 recall이 낮음 → 그 라벨을 다른 조건으로 1~2회차 더 수집
- 위험한 혼동 경고(주먹↔손 펴기, 주먹→엄지 척, 그 밖→엄지 척·OK 사인) → 두 라벨 모두 더 수집
- 전체가 낮음 → 수집할 때 손이 화면 밖으로 나갔거나 라벨을 잘못 눌렀을 수 있음. CSV를 지우고 다시

---

## 3. 실시간 확인

```bash
python realtime_test.py
python realtime_test.py --window 8 --votes 5     # 반응을 빠르게
python realtime_test.py --min-prob 0.8           # 오인식을 줄이기
python realtime_test.py --no-smooth              # 떨림 필터를 끄고 비교
```

화면 표시:
- `raw`: 프레임 하나의 결과. 확률이 0.7 미만이면 `NONE (후보 확률)`
- `confirmed`: 최근 10프레임 중 7프레임 이상 같을 때 바뀜. 그 전에는 이전 값 유지
- `action`: 확정값이 **바뀌는 순간에만** 한 번 나오는 명령 (START, STOP, MODE_SWITCH, FORWARD, TURN, SPIN, NONE). OK 사인은 확정 뒤 2초 더 유지해야 나옴. 터미널에도 기록
- `latency`: 손이 처음 보인 뒤 명령이 나올 때까지 걸린 시간
- `fps`: 처리 속도 (15 미만이면 빨간색)

**합격 기준 (시나리오 M1)**
- 동작마다 20번씩 해서 93% 이상 맞게 확정 (20번 중 19번 이상)
- 주먹 ↔ 손 펴기, 주먹 → 엄지 척, 그 밖의 모양 → 엄지 척·OK 사인을 잘못 확정한 경우 0번
- 손을 든 뒤 확정까지 1초 이하
- 손을 내리면 NONE으로 돌아감

---

## 4. 테스트

```bash
python -m pytest -q tests          # 전체 (웹캠 필요 없음, 5초)
python -m pytest -q tests -k error # 예외 처리만
```

코드를 고친 뒤에는 항상 돌려 보세요.

---

## 설정 바꾸기 (환경변수)

튜닝할 숫자는 코드에 직접 쓰지 않고 `hand_gesture/config.py`에 모아 두었습니다. 파일을 고치지 않고
`GESTURE_<구역>_<항목>` 환경변수로 덮어쓸 수 있습니다. 실행 옵션(`--camera` 등)이 있으면 그것이 우선합니다.

```bash
GESTURE_CAMERA_DEVICE=/dev/video2 python realtime_test.py
GESTURE_CONFIRM_MIN_PROB=0.8 GESTURE_CONFIRM_HOLD_SECONDS_OK_SIGN=3 python realtime_test.py
GESTURE_PATHS_DATASET_CSV=/data/gestures.csv python train_model.py
```

| 구역 | 항목 (환경변수 끝부분) | 기본값 |
| --- | --- | --- |
| `PATHS` | `DATASET_CSV`, `CLASSIFIER_MODEL`, `LANDMARKER_MODEL` | `data/`, `models/` 아래 |
| `CAMERA` | `DEVICE` `WIDTH` `HEIGHT` `FPS` `FLIP` `THREADED` `OPEN_RETRIES` `RECONNECT_INTERVAL` | 0, 640, 480, 30 |
| `DETECTOR` | `NUM_HANDS` `MIN_DETECTION_CONFIDENCE` `SWAP_HANDEDNESS` | 2, 0.5, true |
| `SMOOTHING` | `ENABLED` `MIN_CUTOFF` `BETA_WORLD` `BETA_IMAGE` | true, 1.5, 30, 5 |
| `CONFIRM` | `WINDOW` `MIN_VOTES` `MIN_PROB` | 10, 7, 0.7 |
| `CONFIRM_HOLD_SECONDS_<라벨>` | 라벨이 확정된 뒤 유지해야 명령이 나가는 시간(초) | `OK_SIGN` 2.0 |
| `COLLECT` | `COUNT` `DELAY` `MIN_SESSIONS` | 100, 2.0, 3 |
| `TRAIN` | `AUGMENT_COPIES` `AUGMENT_NOISE_M` `CV_SPLITS` `SEED` `N_ESTIMATORS` `MIN_SAMPLES_LEAF` | 2, 0.003, 5, 0, 150, 1 |
| `RUNTIME` | `MAX_CONSECUTIVE_ERRORS` `MIN_FPS` `POINTING_DEADBAND` | 30, 15, 0.3 |

잘못된 값(숫자가 아님, 범위 밖, 없는 라벨)은 `잘못된 설정: ...` 한 줄로 알리고 종료합니다(종료 코드 2).
라벨 키·명령은 `labels.py`의 표, 위험한 혼동 목록도 `labels.py`에 있습니다.

## 코드 구조

```
gesture/
  collect_data.py / train_model.py / realtime_test.py   실행 스크립트 (옵션을 읽어 apps의 클래스를 부름)
  hand_gesture/                패키지 (ROS 노드에서 그대로 import)
    config.py      설정값 dataclass + 값 검사 + 환경변수 덮어쓰기. 나중에 ROS 파라미터로 옮길 것
    labels.py      Gesture(라벨, 키·명령 표), Action/Command, 위험한 혼동 목록
    camera.py      Camera, ThreadedCamera(최신 프레임만), 재연결, FpsMeter
    detector.py    HandDetector(MediaPipe), Hand(검출 결과), largest_hand
    filters.py     OneEuroFilter, HandSmoother
    features.py    FeatureExtractor(추상) → ShapeFeatures, OrientationFeatures, CombinedFeatures(조합),
                   HandShapeFeatures(기본 = 모양 + 방향), LandmarkAugmenter
    classifier.py  GestureClassifier(학습·저장·불러오기·예측), Prediction
    confirm.py     MajorityVoteConfirmer(다수결 + 히스테리시스), HoldGate(OK 사인 2초 유지)
    pipeline.py    GestureRecognizer: 프레임 → 명령. ROS 노드는 이것만 쓰면 됨
    dataset.py     LandmarkDataset(CSV 읽기·쓰기), Samples
    collection.py  SampleCollector(수집 진행 상태)
    evaluation.py  SessionCrossValidator(회차 단위 검증, 탐색), EvaluationReport
    visualize.py   Overlay, Window
    errors.py      GestureError와 하위 예외
    cli.py         실행 스크립트 공통 (로그, 옵션 덮어쓰기, 오류 → 종료 코드)
    apps/          실행 프로그램 본체: CameraApp(공통 뼈대) → CollectApp, RealtimeApp / Trainer
  tests/           단위 테스트 60개 + 가짜 손 생성기
```

ROS 노드에서 쓰는 방법 (4단계):

```python
from hand_gesture import GestureRecognizer, GestureConfig
recognizer = GestureRecognizer.from_config(GestureConfig())
result = recognizer.process(bgr_image, timestamp)
if result.command is not None:      # 확정값이 바뀐 순간에만
    publish(result.command.action, result.command.direction, result.confidence)
# 수동 회전(TURN)은 라벨이 그대로인 채 왼쪽↔오른쪽만 바뀔 수 있으므로,
# 방향은 command가 아니라 매 프레임의 result.direction을 보세요 (확정값이 POINT_SIDE일 때만 LEFT/RIGHT)
```

## 성능을 위해 쓴 알고리즘

| 알고리즘 | 위치 | 효과 |
| --- | --- | --- |
| 손바닥 좌표계 정규화 | features.py | 손목 원점, 손바닥 법선 기준 3D 회전. 손을 기울이거나 손등을 보여도 같은 값. 가짜 손 시험에서 수집보다 많이 기울였을 때(±60°) 정확도 91.1% → 100% |
| 관절 각도·끝마디 거리 특징 | features.py | 손가락이 펴졌는지를 직접 나타냄. 손가락 모양 구분에 가장 강함 |
| 손 방향 특징 | features.py | 엄지·검지가 향하는 방향. 옆 가리키기(POINT_SIDE)와 검지 세우기(OTHER), 엄지 척과 엄지를 옆으로 둔 주먹은 모양이 같아 방향으로만 구분됨 |
| 왼손 좌우 반전 | features.py | 양손 데이터를 한 모델로 학습 |
| world 좌표 사용 | detector.py | 화면 비율(4:3)·카메라 거리 영향 없음 |
| One Euro 필터 | filters.py | 느릴 때는 떨림 제거, 빠를 때는 지연 최소화 |
| 다수결 + 히스테리시스 | confirm.py | 손 모양이 바뀌는 중간 프레임에 확정값이 깜빡이지 않음 |
| 회차 단위 교차 검증 | evaluation.py | 연속 프레임 때문에 정확도가 부풀려지는 것을 막음 |
| 잡음 증강 | features.py | 학습 데이터에만 MediaPipe 떨림을 흉내 낸 복사본 추가 |
| 단일 스레드 추론 | classifier.py | 한 장 예측 46.8ms → 2.9ms |
| 최신 프레임 카메라 스레드 | camera.py | 처리가 느려져도 옛 프레임이 밀려 지연이 쌓이지 않음 |

## 예외 처리

| 상황 | 처리 |
| --- | --- |
| 시작할 때 카메라 열기 실패 | 1초 간격으로 3번 재시도 후 종료 (계획안: 3번 연속 실패하면 멈춤) |
| 사용 중 웹캠 빠짐 | 1초마다 재연결. 그동안 프레임 없음 → ROS에서는 발행이 끊겨 2초 규칙으로 정지 |
| 요청과 다른 해상도로 열림 | 경고 로그 |
| 모델 파일 없음·깨짐·버전 다름 | 원인과 해결 방법을 한 줄로 알리고 종료 (카메라를 열기 전에 확인) |
| 다른 특징값으로 학습한 모델 | 불러오기 거부, 다시 학습 안내 |
| 한 프레임 인식 오류 | 손 없음으로 처리하고 계속 (노드가 죽으면 정지 명령도 못 받음). 30번 연속이면 종료 |
| 랜드마크 계산이 깨진 프레임 (NaN) | 판단 불가(NONE) |
| 프레임 간격이 0.3초 이상 비었음 | 떨림 필터 초기화 (옛 손과 섞지 않음) |
| 손이 2개 | 가장 크게 보이는 손 하나만 |
| CSV 마지막 줄이 잘림 (강제 종료) | 읽을 때 건너뛰고, 이어 쓸 때 줄바꿈 보정 |
| CSV에 모르는 라벨·NaN | 건너뛰고 몇 줄인지 경고 |
| 예전 형식 CSV | 이어 쓰지 않고 안내 |
| 라벨이 1종류, 회차가 1번뿐 | 학습 거부, 안내 |
| 잘못된 설정 (예: votes > window) | 시작할 때 거부 |
| 수집 중 q, 창 닫기, Ctrl+C | 녹화 중이던 회차까지 저장하고 종료 |

종료 코드: 0 정상, 1 파일·카메라·데이터 문제, 2 잘못된 설정, 130 Ctrl+C (나중에 launch 파일의 재시작 판단에 씀)

## 오늘 모은 데이터에 대해

오늘 데이터는 연습용입니다. 4단계에서 웹캠(ZIO-C960)을 작업대 위 최종 위치에 고정한 뒤 다시 모으고,
PC 3에서 다시 학습합니다. 지금 연결된 웹캠은 ABKO APC930입니다.

## 남는 시간에 (4단계 준비)

1. LIMO와 PC 3의 ROS 버전, Python 버전 확인: `echo $ROS_DISTRO`, `lsb_release -a`, `python3 --version`
2. PC 3에서 `pip install mediapipe`가 되는지 확인. Python 3.8이면 별도 대책 필요
3. `sudo apt install v4l-utils` 후 `v4l2-ctl --list-ctrls`, `v4l2-ctl --list-formats-ext`로 ZIO-C960 확인
