// 계획안 부록 A 의 토픽 이름. Unity 와 실물이 같은 이름을 써야 나머지 노드를
// 바꾸지 않아도 되므로(CONVENTIONS 6.3) 여기 한곳에 모아 두고 상수로만 쓴다.
// 이름을 바꿀 때는 이 파일과 계획안 부록 A 를 같은 PR 에서 함께 고친다.
namespace ToyFactory.Robot
{
    public static class RosTopics
    {
        /// <summary>LIMO 속도 명령. 상태 머신(PC 2) → LIMO, 20 Hz</summary>
        public const string CmdVel = "/cmd_vel";

        /// <summary>LIMO 앞 카메라 압축 영상. Unity → 라인 검출·ArUco·YOLO 노드</summary>
        public const string LimoCameraCompressed = "/limo/camera/image_raw/compressed";

        /// <summary>LIMO 카메라 프레임 이름 (URDF 의 camera_link)</summary>
        public const string LimoCameraFrame = "camera_link";

        /// <summary>FR5 실물 관절값(rad, j1~j6). fr5_joint_bridge.py(PC 2) → Unity, 20 Hz</summary>
        public const string Fr5JointStates = "/fr5/joint_states";
    }
}
