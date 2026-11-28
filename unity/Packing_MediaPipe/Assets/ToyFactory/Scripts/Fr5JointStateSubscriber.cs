// FR5 관절 따라가기: 실물 FR5 의 관절값(/fr5/joint_states)을 받아 URDF 모델을 같은 자세로 둔다.
//
// 발행은 ros/fr5_bridge/fr5_joint_bridge.py 가 한다 (Fairino SDK 로 읽기만 하고 로봇은 움직이지 않는다).
// 관절은 URDF 관절 이름(j1~j6)으로 찾고, ArticulationBody 의 xDrive.target(도)에 넣는다.
// 드라이브 강성은 메뉴 ToyFactory → URDF 로봇 세우기 에서 맞춘다. 키보드 조작기(Controller)가
// 켜져 있으면 같은 드라이브를 덮어쓰므로 그 메뉴로 끄고 쓴다.
//
// 실물과 방향·영점이 다르면 관절별 부호(m_Signs)와 오프셋(m_OffsetsDeg)으로 맞춘다.
using System.Collections.Generic;
using RosMessageTypes.Sensor;
using ToyFactory.Arm;
using Unity.Robotics.ROSTCPConnector;
using Unity.Robotics.UrdfImporter;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/FR5 Joint State Subscriber")]
    public class Fr5JointStateSubscriber : MonoBehaviour
    {
        static readonly string[] k_JointNames = { "j1", "j2", "j3", "j4", "j5", "j6" };

        [Header("ROS")]
        [Tooltip("구독할 관절 상태 토픽. fr5_joint_bridge.py 의 topic 파라미터와 같아야 한다")]
        [SerializeField] string m_JointStatesTopic = RosTopics.Fr5JointStates;

        [Tooltip("이 시간(초) 동안 새 값이 없으면 끊김 경고를 한 번 띄운다")]
        [SerializeField] float m_InputTimeoutSec = 1f;

        [Header("보정 (j1~j6 순서)")]
        [Tooltip("1 이면 그대로, -1 이면 방향을 뒤집는다")]
        [SerializeField] float[] m_Signs = { 1, 1, 1, 1, 1, 1 };

        [Tooltip("실물 각도에 더하는 값(도)")]
        [SerializeField] float[] m_OffsetsDeg = { 0, 0, 0, 0, 0, 0 };

        readonly Dictionary<string, int> m_IndexByName = new Dictionary<string, int>();
        ArticulationBody[] m_Joints;
        ROSConnection m_Ros;
        bool m_Subscribed;
        InputWatchdog m_Watchdog;

        /// <summary>마지막으로 받은 실물 각도(도, 보정 전). 받은 적 없으면 null</summary>
        public float[] LastActualDeg { get; private set; }

        /// <summary>마지막으로 받은 시각(Time.time)</summary>
        public float LastReceivedTime { get; private set; }

        void Awake()
        {
            for (int i = 0; i < k_JointNames.Length; i++)
                m_IndexByName[k_JointNames[i]] = i;

            m_Joints = new ArticulationBody[k_JointNames.Length];
            foreach (UrdfJoint joint in GetComponentsInChildren<UrdfJoint>(true))
            {
                if (m_IndexByName.TryGetValue(joint.jointName, out int index)
                    && joint.TryGetComponent(out ArticulationBody body))
                    m_Joints[index] = body;
            }

            for (int i = 0; i < m_Joints.Length; i++)
            {
                if (m_Joints[i] == null)
                    Debug.LogError($"[ToyFactory] FR5 관절 '{k_JointNames[i]}' 를 찾지 못했습니다. " +
                                   "이 컴포넌트를 URDF 로 불러온 FR5 루트에 붙였는지 확인하세요.", this);
            }
        }

        void Start()
        {
            // 씬 다시 불러오기를 끈 상태에서는 이전 Play 의 값이 남아 새 값처럼 보일 수 있다.
            LastActualDeg = null;
            m_Watchdog = new InputWatchdog(m_InputTimeoutSec);
            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.Subscribe<JointStateMsg>(m_JointStatesTopic, OnJointState);
            m_Subscribed = true;
        }

        void OnDestroy()
        {
            if (m_Subscribed && m_Ros != null)
            {
                m_Ros.Unsubscribe(m_JointStatesTopic);
                m_Subscribed = false;
            }
        }

        void Update()
        {
            if (m_Watchdog != null && m_Watchdog.JustTimedOut(Time.time))
            {
                Debug.LogWarning($"[ToyFactory] {m_JointStatesTopic} 이 {m_InputTimeoutSec} 초째 들어오지 않습니다. " +
                                 "마지막 자세에 멈춥니다.", this);
            }
        }

        void OnJointState(JointStateMsg msg)
        {
            int count = Mathf.Min(msg.name.Length, msg.position.Length);
            float[] actual = LastActualDeg ?? new float[k_JointNames.Length];

            for (int i = 0; i < count; i++)
            {
                if (!m_IndexByName.TryGetValue(msg.name[i], out int index))
                    continue;
                float deg = (float)(msg.position[i] * Mathf.Rad2Deg);
                actual[index] = deg;

                ArticulationBody body = m_Joints[index];
                if (body == null)
                    continue;
                ArticulationDrive drive = body.xDrive;
                drive.target = deg * Sign(index) + Offset(index);
                body.xDrive = drive;
            }

            LastActualDeg = actual;
            LastReceivedTime = Time.time;
            m_Watchdog.Received(Time.time);
        }

        float Sign(int index) => m_Signs != null && index < m_Signs.Length ? m_Signs[index] : 1f;
        float Offset(int index) => m_OffsetsDeg != null && index < m_OffsetsDeg.Length ? m_OffsetsDeg[index] : 0f;
    }
}
