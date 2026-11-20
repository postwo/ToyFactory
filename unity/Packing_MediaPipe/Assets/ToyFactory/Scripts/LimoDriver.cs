// LIMO 주행: /cmd_vel 을 받아 아커만 조향으로 움직인다.
//
// 계획안 7장 '장면 구성'대로 처음에는 바퀴 물리 없이 속도만 적용한다. 본체는 자전거
// 모델로 옮기고, 조향 힌지와 바퀴는 보기용으로만 돌린다.
//
// 아커만은 차동과 달리 제자리에서 돌지 못한다. 속도가 0 이면 아무리 돌려도 방향이
// 바뀌지 않는다. 그래서 배송지에서 키팅 구역으로는 돌아서지 않고 그대로 후진한다.
//
//   자전거 모델:  각속도 = 선속도 * tan(조향각) / 축간
//   뒤집으면:     조향각 = atan(각속도 * 축간 / 선속도)
//   최소 회전 반경 = 축간 / tan(조향 한계) = 0.20 / tan(30도) ≒ 0.35 m
//
// 좌표 변환: ROS 는 x 앞 · y 왼쪽 · z 위(오른손), Unity 는 z 앞 · x 오른쪽 · y 위(왼손).
// 선속도는 linear.x 를 Unity 의 forward 로, 각속도는 angular.z 를 부호를 뒤집어 쓴다.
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

        [Header("차체 (m)")]
        [Tooltip("앞뒤 바퀴 축 사이 거리. 공식 limo_ackerman.xacro 와 같은 0.20")]
        [SerializeField] float m_WheelBaseM = 0.2f;

        [Tooltip("좌우 바퀴 사이 거리. 공식 값 0.14")]
        [SerializeField] float m_TrackM = 0.14f;

        [Tooltip("바퀴 반지름. 지름 0.09 의 절반")]
        [SerializeField] float m_WheelRadiusM = 0.045f;

        [Header("한계")]
        [SerializeField] float m_MaxLinearMps = 0.6f;

        [Tooltip("조향 한계(도). 공식 URDF 의 ±0.523599 rad = ±30도")]
        [SerializeField] float m_MaxSteerDeg = 30f;

        [Tooltip("조향이 이 속도(도/초)보다 빠르게 꺾이지 않는다")]
        [SerializeField] float m_SteerRateDegPerSec = 120f;

        [Header("보기용 부품")]
        [Tooltip("앞바퀴를 매단 조향 힌지. 좌, 우 순서")]
        [SerializeField] Transform[] m_SteeringHinges = new Transform[0];

        [Tooltip("굴릴 바퀴 네 개. ArticulationBody 가 붙은 바퀴는 건드리지 않는다")]
        [SerializeField] Transform[] m_WheelVisuals = new Transform[0];

        [Tooltip("바퀴가 도는 축(바퀴 로컬 좌표). 원기둥 기본 축이 y 다")]
        [SerializeField] Vector3 m_WheelSpinAxis = Vector3.up;

        ROSConnection m_Ros;
        ArticulationBody m_Body;
        bool m_Subscribed;
        float m_TargetLinear;
        float m_TargetAngular;
        float m_SteerDeg;
        double m_LastMessageTime = -1.0;

        /// <summary>지금 적용 중인 선속도(m/s). 음수면 후진. 끊기면 0 이다.</summary>
        public float LinearMps { get; private set; }

        /// <summary>지금 조향각(도). + 가 왼쪽이다.</summary>
        public float SteerDeg { get { return m_SteerDeg; } }

        /// <summary>자전거 모델로 실제로 나오는 각속도(rad/s). ROS 부호 그대로.</summary>
        public float AngularRadps
        {
            get
            {
                if (m_WheelBaseM <= 0f) return 0f;
                return LinearMps * Mathf.Tan(m_SteerDeg * Mathf.Deg2Rad) / m_WheelBaseM;
            }
        }

        /// <summary>지금 조향각으로 그릴 수 있는 회전 반경(m). 직진이면 무한대라 0 을 준다.</summary>
        public float TurnRadiusM
        {
            get
            {
                float tan = Mathf.Tan(m_SteerDeg * Mathf.Deg2Rad);
                return Mathf.Abs(tan) < 1e-4f ? 0f : m_WheelBaseM / tan;
            }
        }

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
            m_TargetAngular = (float)msg.angular.z;
            m_LastMessageTime = Time.timeAsDouble;
        }

        void Update()
        {
            bool stale = m_LastMessageTime < 0.0
                || Time.timeAsDouble - m_LastMessageTime > m_InputTimeoutSec;

            LinearMps = stale ? 0f : m_TargetLinear;

            float dt = Time.deltaTime;
            if (dt <= 0f) return;

            SteerToward(stale ? 0f : DesiredSteerDeg(), dt);
            Move(dt);
            SpinWheels(dt);
        }

        /// <summary>받은 각속도를 내려면 얼마나 꺾어야 하는지.</summary>
        float DesiredSteerDeg()
        {
            // 속도가 거의 0 이면 아커만은 방향을 바꿀 수 없다. 바퀴만 헛돌 뿐이라 0 으로 둔다.
            if (Mathf.Abs(LinearMps) < 0.01f || m_TargetAngular == 0f) return 0f;

            float steerRad = Mathf.Atan(m_TargetAngular * m_WheelBaseM / LinearMps);
            return Mathf.Clamp(steerRad * Mathf.Rad2Deg, -m_MaxSteerDeg, m_MaxSteerDeg);
        }

        void SteerToward(float targetDeg, float dt)
        {
            m_SteerDeg = Mathf.MoveTowards(m_SteerDeg, targetDeg, m_SteerRateDegPerSec * dt);
            ApplySteeringVisual();
        }

        void Move(float dt)
        {
            if (LinearMps == 0f) return;

            // 자전거 모델. 조향각이 0 이면 그냥 직진한다.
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

        /// <summary>
        /// 조향 힌지를 돌린다. 안쪽 바퀴가 바깥쪽보다 더 꺾이는 것(아커만 기하)까지 맞춘다.
        /// 힌지 배열은 좌, 우 순서로 받는다.
        /// </summary>
        void ApplySteeringVisual()
        {
            if (m_SteeringHinges.Length == 0) return;

            float left = m_SteerDeg;
            float right = m_SteerDeg;
            float tan = Mathf.Tan(m_SteerDeg * Mathf.Deg2Rad);
            if (Mathf.Abs(tan) > 1e-4f)
            {
                // 뒤축 중심에서 회전 중심까지 거리. 부호가 곧 도는 방향이다.
                float radius = m_WheelBaseM / tan;
                float inner = Mathf.Atan(m_WheelBaseM / (Mathf.Abs(radius) - m_TrackM * 0.5f)) * Mathf.Rad2Deg;
                float outer = Mathf.Atan(m_WheelBaseM / (Mathf.Abs(radius) + m_TrackM * 0.5f)) * Mathf.Rad2Deg;
                float sign = Mathf.Sign(m_SteerDeg);
                // 왼쪽으로 돌면 왼 바퀴가 안쪽이다.
                left = sign * (sign > 0f ? inner : outer);
                right = sign * (sign > 0f ? outer : inner);
            }

            SetHinge(0, left);
            SetHinge(1, right);
        }

        void SetHinge(int index, float degrees)
        {
            if (index >= m_SteeringHinges.Length) return;
            Transform hinge = m_SteeringHinges[index];
            if (hinge == null) return;
            if (hinge.GetComponent<ArticulationBody>() != null) return;
            // ROS 의 + 는 왼쪽, Unity y 축에서는 음의 회전이다.
            hinge.localRotation = Quaternion.Euler(0f, -degrees, 0f);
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

        /// <summary>에디터 도구가 부품 목록을 채울 때 쓴다. 힌지는 좌, 우 순서.</summary>
        public void SetParts(Transform[] steeringHinges, Transform[] wheels)
        {
            m_SteeringHinges = steeringHinges == null ? new Transform[0] : steeringHinges;
            m_WheelVisuals = wheels == null ? new Transform[0] : wheels;
        }
    }
}
