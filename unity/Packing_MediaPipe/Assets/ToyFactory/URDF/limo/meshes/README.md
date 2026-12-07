# LIMO 시각 메시

AgileX의 [limo_ros2 Humble 메시](https://github.com/agilexrobotics/limo_ros2/tree/humble/limo_description/meshes)를 사용합니다. 본체는 원본의 삼각형과 노멀을 보존하고 중복 데이터를 정리한 약 48.9 MB 파일입니다. 바퀴는 약 11.4 MB인 원본 파일입니다.

`limo.urdf`는 두 파일을 본체와 바퀴의 시각 모델로 불러옵니다. 충돌 형태는 박스와 원기둥입니다. 모델을 다시 줄일 때는 원본의 단위, 축, 원점을 유지합니다.

두 원본 DAE는 [AgileX Limo-Isaac-Sim 메시 배포본](https://github.com/agilexrobotics/Limo-Isaac-Sim/blob/master/limo_description/meshes.zip)의 같은 이름 파일과 바이트 단위로 일치합니다. 재배포 조건은 함께 제공하는 [AgileX BSD 3-Clause 라이선스](LICENSE.txt)를 따릅니다.
