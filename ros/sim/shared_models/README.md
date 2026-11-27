# 공용 모형: 골판지 틀 + 과일 10개

| 폴더 | 용도 | 내용 |
|---|---|---|
| `mujoco/` | MuJoCo 3.x | `tray.xml`(골판지 34 x 27.5cm + 흰 틀), `<과일>.xml` 10개, `meshes/`, `textures/` |
| `urdf/` | Unity URDF Importer 등 | `<과일>.urdf` 10개, `skewers.urdf`(꼬챙이 2개), `meshes/` |

폴더 구조를 유지한 채 복사한다. 단위 m, Z축이 위.
- 틀: 원점은 판 중심의 바닥, x 가 긴 변. 골판지 윗면 z = 1mm
- 과일: 원점은 과일 중심, 구멍은 Z축 방향 지름 12mm. MuJoCo 파일은 자유 관절이 있어 떨어지고 집을 수 있다
- 틀 높이 3cm·두께 5mm, 꼬챙이 간격 14cm 는 추정값
- 과일 겉면 그림은 판매 상품 사진에서 만든 것이라, 외부에 공개하기 전에 사용 권한을 확인한다

## MuJoCo 에서 쓰기

```xml
<mujoco>
  <asset>
    <model name="tray" file="mujoco/tray.xml"/>
    <model name="kiwi" file="mujoco/kiwi.xml"/>
  </asset>
  <worldbody>
    <geom type="plane" size="1 1 0.05"/>
    <frame pos="0.4 0 0"><attach model="tray" body="tray" prefix="t_"/></frame>
    <frame pos="0.4 0 0.03"><attach model="kiwi" body="kiwi" prefix="a_"/></frame>
  </worldbody>
</mujoco>
```

## Unity 에서 쓰기

`urdf/` 를 `Assets/` 아래에 복사하고 `.urdf` 를 오른쪽 클릭 → `Import Robot from Selected URDF file` (Axis: Z Axis).

이 폴더의 파일은 `ros/sim/fr5_mujoco/export_shared.py` 로 만든다. 직접 고치지 않는다.
