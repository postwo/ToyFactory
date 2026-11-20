// LIMO 주행: /cmd_vel 을 받아 차동 구동으로 움직인다.
//
// 계획안 7장 '장면 구성'대로 처음에는 바퀴 물리 없이 속도만 적용한다. 바퀴는
// 보기용으로만 굴리고, 본체는 받은 속도를 그대로 적분해 옮긴다. 나중에 바퀴 구동으로
// 바꿀 때는 URDF 의 continuous 관절을 쓰고 이 스크립트를 끈다.
//
// 좌표 변환: ROS 는 x 앞 · y 왼쪽 · z 위(오른손), Unity 는 z 앞 · x 오른쪽 · y 위(왼손)다.
// 그래서 선속도는 linear.x 를 Unity 의 forward 로, 각속도는 angular.z 를 부호를 뒤집어
// Unity 의 y 축 회전으로 쓴다.
using RosMessageTypes.Geometry;
using Unity.Robotics.ROSTCPConnector;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/LIMO Driver")]
    public class LimoDriver : MonoBehaviour
    {
        [Header("ROS")]
        [Tooltip("구독할 속도 명령 토픽. 계획안 부록 A 의 /cmd_vel")]
        [SerializeField] string m_CmdVelTopic = RosTopics.CmdVel;

        [Tooltip("이 시간(초) 동안 새 명령이 없으면 멈춘다. 계획안 9장 입력 끊김")]
        [SerializeField] float m_InputTimeoutSec = 0.5f;

        [Header("속도 한계 (m/s · rad/s)")]
        [SerializeField] float m_MaxLinearMps = 0.6f;
        [SerializeField] float m_MaxAngularRadps = 1.5f;

        [Header("바퀴 (보기용 회전)")]
        [Tooltip("굴릴 바퀴 Transform. ArticulationBody 가 붙은 바퀴는 건드리지 않는다")]
        [SerializeField] Transform[] m_WheelVisuals = new Transform[0];

        [Tooltip("바퀴 반지름(m). 실측 90 mm 지름")]
        [SerializeField] float m_WheelRadiusM = 0.045f;

        [Tooltip("바퀴가 도는 축(바퀴 로컬 좌표). 원기둥 기본 축이 y 다")]
        [SerializeField] Vector3 m_WheelSpinAxis = Vector3.up;

        ROSConnection m_Ros;
        ArticulationBody m_Body;
        bool m_Subscribed;
        float m_TargetLinear;
        float m_TargetAngular;
        double m_LastMessageTime = -1.0;

        /// <summary>지금 적용 중인 선속도(m/s). 끊기면 0 이다.</summary>
        public float LinearMps { get; private set; }

        /// <summary>지금 적용 중인 각속도(rad/s). ROS 부호 그대로, 왼쪽 회전이 +</summary>
        public float AngularRadps { get; private set; }

        /// <summary>마지막 /cmd_vel 을 받은 뒤 지난 시간(초). 한 번도 못 받았으면 -1</summary>
        public float MessageAgeSec
        {
            get { return m_LastMessageTime < 0.0 ? -1f : (float)(Time.timeAsDouble - m_LastMessageTime); }
        }

        void Start()
        {
            m_Body = GetComponent<ArticulationBody>();
            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.Subscribe<TwistMsg>(m_CmdVelTopic, OnCmdVel);
            m_Subscribed = true;
        }

        void OnDestroy()
        {
            // ROSConnection 은 UnityEngine.Object 라 == 가 오버로드되어 있다. ?. 를 쓰지 않는다.
            if (m_Subscribed && m_Ros != null)
            {
                m_Ros.Unsubscribe(m_CmdVelTopic);
                m_Subscribed = false;
            }
        }

        void OnCmdVel(TwistMsg msg)
        {
            m_TargetLinear = Mathf.Clamp((float)msg.linear.x, -m_MaxLinearMps, m_MaxLinearMps);
            m_TargetAngular = Mathf.Clamp((float)msg.angular.z, -m_MaxAngularRadps, m_MaxAngularRadps);
            m_LastMessageTime = Time.timeAsDouble;
        }

        void Update()
        {
            bool stale = m_LastMessageTime < 0.0
                || Time.timeAsDouble - m_LastMessageTime > m_InputTimeoutSec;

            LinearMps = stale ? 0f : m_TargetLinear;
            AngularRadps = stale ? 0f : m_TargetAngular;

            float dt = Time.deltaTime;
            if (dt <= 0f) return;

            Move(dt);
            SpinWheels(dt);
        }

        void Move(float dt)
        {
            if (LinearMps == 0f && AngularRadps == 0f) return;

            // ROS 의 왼쪽 회전(+)은 Unity y 축에서 음의 회전이다.
            float yawDeg = -AngularRadps * Mathf.Rad2Deg * dt;
            Quaternion nextRotation = transform.rotation * Quaternion.Euler(0f, yawDeg, 0f);
            Vector3 nextPosition = transform.position + nextRotation * Vector3.forward * (LinearMps * dt);

            // URDF 로 불러온 로봇은 뿌리에 ArticulationBody 가 있어 Transform 을 직접 옮기면
            // 물리와 싸운다. 그럴 때는 TeleportRoot 로 옮긴다.
            if (m_Body != null && m_Body.isRoot)
            {
                m_Body.TeleportRoot(nextPosition, nextRotation);
            }
            else
            {
                transform.SetPositionAndRotation(nextPosition, nextRotation);
            }
        }

        void SpinWheels(float dt)
        {
            if (m_WheelRadiusM <= 0f || LinearMps == 0f) return;

            float spinDeg = LinearMps / m_WheelRadiusM * Mathf.Rad2Deg * dt;
            for (int i = 0; i < m_WheelVisuals.Length; i++)
            {
                Transform wheel = m_WheelVisuals[i];
                if (wheel == null) continue;
                // 물리로 굴러가는 바퀴는 스크립트가 돌리지 않는다.
                if (wheel.GetComponent<ArticulationBody>() != null) continue;
                wheel.Rotate(m_WheelSpinAxis, spinDeg, Space.Self);
            }
        }

        /// <summary>에디터 도구가 바퀴 목록을 채울 때 쓴다.</summary>
        public void SetWheelVisuals(Transform[] wheels)
        {
            m_WheelVisuals = wheels == null ? new Transform[0] : wheels;
        }
    }
}
