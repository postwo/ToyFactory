// 재현 모드: 대시보드가 녹화를 다시 틀면 모델이 /replay/* 를 따라 움직인다.
//
// 로봇에 명령을 보내지 않고 Unity 안의 모델만 움직인다. 재현 중에도 실물 값은 계속 받아
// 두었다가(수신 상태가 정확하도록) 실시간으로 돌아오면 마지막 실물 자세로 옮긴다.
using RosMessageTypes.Nav;
using RosMessageTypes.Sensor;
using RosMessageTypes.Std;
using ToyFactory.Twin;
using Unity.Robotics.ROSTCPConnector;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/Replay Mode Controller")]
    public class ReplayModeController : MonoBehaviour
    {
        [Header("대상 (비워 두면 씬에서 찾는다)")]
        [SerializeField] Fr5JointStateSubscriber m_Joints;
        [SerializeField] Fr5GripperSubscriber m_Gripper;
        [Tooltip("Follow Odometry 가 켜진 LIMO")]
        [SerializeField] LimoDriver m_Limo;

        [Header("전환")]
        [Tooltip("이 시간(초) 동안 /replay/control 이 없으면 실시간으로 돌아간다")]
        [SerializeField] float m_TimeoutSec = 5f;

        [Tooltip("시점 이동 직후 이 시간(초) 동안은 바로 그 자세로 옮긴다")]
        [SerializeField] float m_SeekWindowSec = 0.5f;

        ROSConnection m_Ros;
        ReplayModeState m_State;

        // 제어보다 먼저 도착해도 잃지 않게 마지막 값을 보관한다.
        JointStateMsg m_LastJoints;
        Float32Msg m_LastGripper;
        OdometryMsg m_LastOdometry;
        OdometryMsg m_Origin;

        static double Now => Time.realtimeSinceStartupAsDouble;

        void Start()
        {
            if (m_Joints == null) m_Joints = FindAnyObjectByType<Fr5JointStateSubscriber>();
            if (m_Gripper == null) m_Gripper = FindAnyObjectByType<Fr5GripperSubscriber>();
            if (m_Limo == null) m_Limo = LimoDriver.FindFollowingOdometry();

            m_State = new ReplayModeState(m_TimeoutSec, m_SeekWindowSec);
            ForgetValues();

            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.Subscribe<StringMsg>(RosTopics.ReplayControl, OnControl);
            m_Ros.Subscribe<JointStateMsg>(RosTopics.ReplayFr5JointStates, OnJoints);
            m_Ros.Subscribe<Float32Msg>(RosTopics.ReplayFr5GripperPosition, OnGripper);
            m_Ros.Subscribe<OdometryMsg>(RosTopics.ReplayOdometry, OnOdometry);
            m_Ros.Subscribe<OdometryMsg>(RosTopics.ReplayOdometryOrigin, OnOrigin);
        }

        void OnDestroy()
        {
            if (m_Ros == null) return;
            m_Ros.Unsubscribe(RosTopics.ReplayControl);
            m_Ros.Unsubscribe(RosTopics.ReplayFr5JointStates);
            m_Ros.Unsubscribe(RosTopics.ReplayFr5GripperPosition);
            m_Ros.Unsubscribe(RosTopics.ReplayOdometry);
            m_Ros.Unsubscribe(RosTopics.ReplayOdometryOrigin);
        }

        void Update()
        {
            if (m_State != null && m_State.Expire(Now) == ReplayChange.Exited)
            {
                Debug.LogWarning($"[ToyFactory] {RosTopics.ReplayControl} 이 {m_TimeoutSec} 초째 없어 실시간으로 돌아갑니다.", this);
                Leave();
            }
        }

        void OnGUI()
        {
            if (m_State == null || !m_State.IsReplaying) return;
            ReplayControl current = m_State.Current;
            GUI.Box(new Rect(10, 10, 260, 28),
                $"재현 중 · {current.t:F1} 초 · {(current.playing ? "재생" : "일시정지")}");
        }

        void OnControl(StringMsg msg)
        {
            ReplayChange change = m_State.Apply(ReplayControl.Parse(msg.data), Now);
            if (change == ReplayChange.Exited)
            {
                Leave();
                return;
            }
            if (change == ReplayChange.Entered) Enter();
            if (m_State.IsSeeking(Now)) ShowLatest();
        }

        void OnJoints(JointStateMsg msg)
        {
            m_LastJoints = msg;
            if (m_State.IsReplaying && m_Joints != null) m_Joints.ShowReplay(msg, m_State.IsSeeking(Now));
        }

        void OnGripper(Float32Msg msg)
        {
            m_LastGripper = msg;
            if (m_State.IsReplaying && m_Gripper != null) m_Gripper.ShowReplay(msg.data);
        }

        void OnOdometry(OdometryMsg msg)
        {
            m_LastOdometry = msg;
            if (m_State.IsReplaying && m_Limo != null) m_Limo.ShowReplayOdometry(msg);
        }

        void OnOrigin(OdometryMsg msg)
        {
            m_Origin = msg;
            if (!m_State.IsReplaying || m_Limo == null) return;
            m_Limo.SetReplayOrigin(msg);
            if (m_LastOdometry != null) m_Limo.ShowReplayOdometry(m_LastOdometry);
        }

        void Enter()
        {
            if (m_Joints != null) m_Joints.BeginReplay();
            if (m_Gripper != null) m_Gripper.BeginReplay();
            if (m_Limo != null)
            {
                m_Limo.BeginReplay();
                if (m_Origin != null) m_Limo.SetReplayOrigin(m_Origin);
            }
            ShowLatest();
        }

        void ShowLatest()
        {
            if (m_Joints != null && m_LastJoints != null) m_Joints.ShowReplay(m_LastJoints, true);
            if (m_Gripper != null && m_LastGripper != null) m_Gripper.ShowReplay(m_LastGripper.data);
            if (m_Limo != null && m_LastOdometry != null) m_Limo.ShowReplayOdometry(m_LastOdometry);
        }

        void Leave()
        {
            if (m_Joints != null) m_Joints.EndReplay();
            if (m_Gripper != null) m_Gripper.EndReplay();
            if (m_Limo != null) m_Limo.EndReplay();
            // 다음 재현에 지난 녹화의 자세가 잠깐 보이지 않게 지운다.
            ForgetValues();
        }

        void ForgetValues()
        {
            m_LastJoints = null;
            m_LastGripper = null;
            m_LastOdometry = null;
            m_Origin = null;
        }
    }
}
