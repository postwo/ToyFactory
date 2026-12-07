// 계획안 부록 A 의 토픽 이름. Unity 와 실물이 같은 이름을 써야 나머지 노드를
// 바꾸지 않아도 되므로(CONVENTIONS 6.3) 여기 한곳에 모아 두고 상수로만 쓴다.
// 이름을 바꿀 때는 이 파일과 계획안 부록 A 를 같은 PR 에서 함께 고친다.
namespace ToyFactory.Robot
{
    public static class RosTopics
    {
        /// <summary>LIMO 속도 명령. 상태 머신(PC 2) → LIMO, 20 Hz</summary>
        public const string CmdVel = "/cmd_vel";

        /// <summary>
        /// LIMO 실물 위치(EKF: 바퀴 + IMU). LIMO → Unity.
        /// 바퀴만 쓰는 /odom 은 왕복할수록 방향이 크게 틀어진다.
        /// </summary>
        public const string FilteredOdometry = "/odometry/filtered";

        /// <summary>LIMO 앞 카메라 압축 영상. Unity → 라인 검출·ArUco·YOLO 노드</summary>
        public const string LimoCameraCompressed = "/limo/camera/image_raw/compressed";

        /// <summary>LIMO 카메라 프레임 이름 (URDF 의 camera_link)</summary>
        public const string LimoCameraFrame = "camera_link";

        /// <summary>FR5 실물 관절값(rad, j1~j6). fr5_joint_bridge.py(PC 2) → Unity, 20 Hz</summary>
        public const string Fr5JointStates = "/fr5/joint_states";

        /// <summary>FR5 실물 그리퍼 열림(%, 100 열림). fr5_joint_bridge.py(PC 2) → Unity, 10 Hz</summary>
        public const string Fr5GripperPosition = "/fr5/gripper_position";

        /// <summary>인식한 과일 카드의 번호(JSON). card_reader_node → Unity, 카드를 읽을 때마다</summary>
        public const string CardPage = "/perception/card_page";

        /// <summary>작업박스 재료의 종류·위치(JSON). publish_workbox.py → Unity, 스캔할 때마다</summary>
        public const string WorkboxItems = "/perception/workbox_items";

        /// <summary>작업박스에서 재료를 집었다(JSON). run_kitting.py → Unity</summary>
        public const string KittingPicked = "/kitting/picked_item";

        /// <summary>키팅박스 칸에 재료를 넣었다(JSON). run_kitting.py → Unity</summary>
        public const string KittingPlaced = "/kitting/placed_item";

        /// <summary>
        /// LIMO 의 실제 위치(테스트·대시보드용). Unity → rosbridge → 대시보드, evaluate.py.
        /// 로봇 쪽 노드는 이 토픽을 쓰지 않는다 (test-scenarios.md 측정 지표)
        /// </summary>
        public const string GroundTruth = "/sim/ground_truth";

        /// <summary>전체 보기 카메라 시점 명령. 대시보드 → rosbridge → Unity (시뮬레이션 전용)</summary>
        public const string OverviewCameraCommand = "/sim/overview_camera/cmd";

        /// <summary>FR5 손목 카메라 압축 영상. Unity → rosbridge → 대시보드 (시뮬레이션 전용)</summary>
        public const string Fr5WristCameraCompressed = "/sim/fr5/wrist_camera/image_raw/compressed";

        /// <summary>디지털트윈 동기화 값(JSON). Unity → rosbridge → 대시보드, 2 Hz</summary>
        public const string TwinMetrics = "/twin/metrics";

        // 재현 모드. 대시보드 → rosbridge → Unity. 원래 토픽과 섞이지 않게 /replay/ 를 쓴다.
        public const string ReplayControl = "/replay/control";
        public const string ReplayFr5JointStates = "/replay/fr5/joint_states";
        public const string ReplayFr5GripperPosition = "/replay/fr5/gripper_position";
        public const string ReplayOdometry = "/replay/odometry/filtered";

        /// <summary>녹화의 첫 LIMO 위치. 재현에서 씬의 출발점에 놓는다</summary>
        public const string ReplayOdometryOrigin = "/replay/odometry/origin";

        /// <summary>GroundTruth 위치의 기준 좌표계 이름. 작업장 씬의 원점</summary>
        public const string WorldFrame = "map";
    }
}
