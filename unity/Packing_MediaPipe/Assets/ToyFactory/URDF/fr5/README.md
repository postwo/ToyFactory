# FR5 URDF (Unity 임포트용 사본)

## 출처

`ros/sim/fr5_mujoco/` 의 파일을 가져온 사본이다. 원본은 MuJoCo 시뮬레이션용이고,
SolidWorks URDF Exporter 가 뽑은 것이다 (`<robot name="fr5v6">`).

| 항목 | 내용 |
|:---|:---|
| 링크 | 9개 — `world`, `base_link`, `j1_Link` ~ `j6_Link`, `tool_Link` |
| 조인트 | 8개 — `world`(fixed), `j1` ~ `j6`(revolute), `tool`(fixed) |
| 메시 | STL 7개 (visual·collision 공용) |
| 그리퍼 | **없음.** URDF 는 `tool_Link` 에서 끝난다 |

## 원본과 다른 점 두 가지

Unity URDF Importer 가 읽을 수 있게 두 군데를 바꿨다. 원본 로직은 건드리지 않았다.

1. **`<mujoco><compiler meshdir="meshes/" .../></mujoco>` 줄을 지웠다.**
   MuJoCo 가 메시 폴더를 찾는 용도라 Unity 에서는 쓰임이 없다.

2. **STL 을 `meshes/` 에서 꺼내 `fr5.urdf` 와 같은 폴더에 두었다.**
   URDF 안의 메시 참조가 `filename="base_link.STL"` 처럼 경로 없는 파일 이름이다.
   원본은 위 `meshdir` 설정으로 `meshes/` 를 찾았지만, Unity 임포터는 그 태그를 모르고
   URDF 가 있는 폴더(package root) 기준으로 찾는다. 그래서 평평하게 두어야 해결된다.

줄바꿈이 CRLF 에서 LF 로 바뀌었다. 내용 차이는 아니다.

**원본이 바뀌면 이 사본도 다시 만들어야 한다.** 자동으로 따라가지 않는다.

## 임포트 방법

1. Project 창에서 `fr5.urdf` 우클릭 → **Import Robot from Selected URDF file**
2. 대화상자에서
   - **Select Axis Type: Y Axis** — Unity 는 Y 축이 위다. 기본값이 맞다
   - **Mesh Decomposer: `unity`** — 선택지는 `unity` 와 `vHACD` 둘뿐이다.
     `unity` 는 메시마다 `MeshCollider` 하나에 `convex = true` 를 걸어 볼록 껍질 한 개만 만든다.
     기본값 `vHACD` 는 메시를 여러 볼록 조각으로 분해해서 메시 7개에 몇 분씩 걸린다.
     충돌 정확도가 필요해지는 8단계 전까지는 `unity` 로 둔다

임포트가 끝나면 씬에 `fr5v6` 오브젝트가 생기고, 같은 폴더에 STL 마다 `.prefab` 이 만들어진다.

## 아직 없는 URDF

| 로봇 | 상태 |
|:---|:---|
| FR5 | 이 폴더 |
| LIMO | **없음.** AgileX `limo_description` 에서 가져와야 한다 |
| 흡착 매니퓰레이터 | **없음.** 어떤 모델인지도 문서에 없다 |

계획안 2단계는 "키보드로 가상 LIMO 주행"이 완료 기준인데 LIMO URDF 가 없다.
다만 장면 구성이 "처음에는 바퀴 물리 없이 속도만 적용"이라고 해 두었으므로,
박스에 카메라를 붙여 시작하고 URDF 는 나중에 갈아끼우면 된다.
