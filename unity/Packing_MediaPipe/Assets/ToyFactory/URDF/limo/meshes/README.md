# LIMO 메시 넣는 자리

AgileX 공식 메시는 그대로 쓰기에 너무 큽니다 (`limo_base.dae` 52 MB,
`limo_wheel.dae` 11 MB). 폴리곤을 줄여서 여기에 넣습니다.

넣을 파일은 두 개입니다. 이름을 그대로 맞춰 주세요.

| 파일 | 목표 크기 |
| --- | --- |
| `limo_base.dae` | 1.5 MB 아래 |
| `limo_wheel.dae` | 0.5 MB 아래 |

## 원본 받는 곳

```
https://raw.githubusercontent.com/agilexrobotics/limo_ros2/humble/limo_description/meshes/limo_base.dae
https://raw.githubusercontent.com/agilexrobotics/limo_ros2/humble/limo_description/meshes/limo_wheel.dae
```

BSD-3-Clause 입니다. `.stl` 판도 있지만 `.dae` 가 재질 정보를 들고 있어 보기에 낫습니다.

## 줄이는 법 (Blender)

1. **File → Import → Collada (.dae)** 로 원본을 엽니다.
2. 메시를 고르고 **Modifier → Decimate → Collapse**, Ratio 를 0.05 정도부터 내려 봅니다.
   삼각형 2만 개 아래면 충분합니다.
3. **File → Export → Collada (.dae)** 로 내보냅니다.

## 주의: 원점과 방향을 건드리지 마세요

URDF 가 메시를 놓는 위치는 메시 자체의 원점을 기준으로 잡혀 있습니다. Blender 에서
오브젝트를 옮기거나 돌리거나 `Apply Transform` 을 하면 로봇에 붙였을 때 어긋납니다.

- `limo_base.dae` 는 **원점이 바닥면**에 있고, 차체가 **+y 쪽을 봅니다**.
  그래서 URDF 에서 `rpy="0 0 1.57"` 로 돌려 앞(+x)을 보게 맞춥니다.
- `limo_wheel.dae` 는 **원점이 바퀴 한가운데**입니다.

줄이기만 하고 위치·회전·배율은 그대로 두시면 됩니다.

## 넣은 다음

`limo.urdf` 의 `<visual>` 안 `<geometry>` 를 박스·원기둥에서 이 메시로 바꿔야 합니다.
충돌(`<collision>`)은 박스·원기둥 그대로 둡니다 — 메시 충돌체는 무겁고, 움직이는
바디에는 convex 로만 쓸 수 있어 어차피 뭉툭해집니다.

이 폴더에 파일이 들어오면 말씀해 주세요. URDF 쪽은 맞춰 두겠습니다.

## git

리포 `.gitattributes` 가 `*.dae` 를 LFS 로 보냅니다 (84줄). 이 리포의 첫 LFS 파일이
되므로, 커밋 전에 한 번 확인해 주세요.

```bash
git lfs install
git lfs track            # *.dae 가 보이는지
git lfs ls-files         # 커밋 뒤 실제로 LFS 로 잡혔는지
```
