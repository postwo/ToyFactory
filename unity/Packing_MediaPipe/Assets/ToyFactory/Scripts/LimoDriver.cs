// LIMO 주행: /cmd_vel 을 받아 아커만 조향으로 움직인다.
//
// 물리 모드는 WheelCollider로 구동한다. 간이 모드는 자전거 모델로 차체를 옮긴다.
//
// 아커만은 차동과 달리 제자리에서 돌지 못한다. 속도가 0 이면 아무리 돌려도 방향이
// 바뀌지 않는다. 그래서 배송지에서 키팅 구역으로는 돌아서지 않고 그대로 후진한다.
//
//   자전거 모델:  각속도 = 선속도 * tan(조향각) / 축간
//   뒤집으면:     조향각 = atan(각속도 * 축간 / 선속도)
//   뒤축 중심 최소 회전 반경 = 축간 / tan(안쪽 앞바퀴 조향 한계) + 윤거 / 2
//
// 좌표 변환: ROS 는 x 앞 · y 왼쪽 · z 위(오른손), Unity 는 z 앞 · x 오른쪽 · y 위(왼손).
// 선속도는 linear.x 를 Unity 의 forward 로, 각속도는 angular.z 를 부호를 뒤집어 쓴다.
using RosMessageTypes.Geometry;
using RosMessageTypes.Nav;
using Unity.Robotics.ROSTCPConnector;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/LIMO Driver")]
    public class LimoDriver : MonoBehaviour
    {
        [Header("ROS")]
        [Tooltip("실물 LIMO가 발행한 오도메트리로 씬의 위치와 방향을 갱신한다.")]
        [SerializeField] bool m_FollowOdometry;
        [SerializeField] string m_OdometryTopic = RosTopics.FilteredOdometry;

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

        [Header("물리 주행")]
        [SerializeField] bool m_PhysicsDrive;
        [SerializeField] float m_ChassisMassKg = 4.8f;
        [SerializeField] float m_MaxWheelTorqueNm = 0.18f;
        [SerializeField] float m_BrakeTorqueNm = 0.3f;

        ROSConnection m_Ros;
        ArticulationBody m_Body;
        Rigidbody m_Chassis;
        WheelCollider[] m_PhysicsWheels;
        Quaternion[] m_MeshRotations;
        string m_SubscribedTopic;
        Pose m_SceneOrigin;
        Vector2 m_OdometryOrigin;
        float m_OdometryOriginYaw;
        bool m_HasOdometryOrigin;
        bool m_Replaying;
        OdometryMsg m_LastLiveOdometry;
        // 재현하는 동안 보관하는 실시간의 출발점
        (bool has, Vector2 position, float yaw) m_LiveOrigin;
        float m_OdometryAngularRadps;
        float m_TargetLinear;
        float m_TargetAngular;
        float m_SteerDeg;
        double m_LastMessageTime = -1.0;

        /// <summary>실물 odometry 를 따라가도록 설정됐는지</summary>
        public bool FollowsOdometry => m_FollowOdometry;

        /// <summary>마지막으로 쓴 odometry 를 받은 시각(Time.realtimeSinceStartupAsDouble). 없으면 null</summary>
        public double? LastOdometryRealtime { get; private set; }

        /// <summary>지금 적용 중인 선속도(m/s). 음수면 후진. 끊기면 0 이다.</summary>
        public float LinearMps { get; private set; }

        /// <summary>지금 조향각(도). + 가 왼쪽이다.</summary>
        public float SteerDeg { get { return m_SteerDeg; } }

        /// <summary>자전거 모델로 실제로 나오는 각속도(rad/s). ROS 부호 그대로.</summary>
        public float AngularRadps
        {
            get
            {
                if (m_FollowOdometry) return InputIsStale ? 0f : m_OdometryAngularRadps;
                if (m_Chassis != null)
                    return -Vector3.Dot(m_Chassis.angularVelocity, transform.up);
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

        /// <summary>마지막 주행 메시지를 받은 뒤 지난 시간(초). 한 번도 못 받았으면 -1</summary>
        public float MessageAgeSec
        {
            get { return m_LastMessageTime < 0.0 ? -1f : (float)(Time.timeAsDouble - m_LastMessageTime); }
        }

        void Start()
        {
            LastOdometryRealtime = null;
            m_Replaying = false;
            m_LastLiveOdometry = null;
            m_Body = GetComponent<ArticulationBody>();
            if (!m_FollowOdometry && m_PhysicsDrive && !InitializePhysics())
            {
                enabled = false;
                return;
            }
            m_Ros = ROSConnection.GetOrCreateInstance();
            if (m_FollowOdometry)
            {
                m_SceneOrigin = new Pose(transform.position, transform.rotation);
                m_SubscribedTopic = m_OdometryTopic;
                m_Ros.Subscribe<OdometryMsg>(m_SubscribedTopic, OnOdometry);
                Debug.Log($"[ToyFactory] LIMO odometry: waiting for {m_SubscribedTopic} via "
                    + $"{m_Ros.RosIPAddress}:{m_Ros.RosPort}.", this);
            }
            else
            {
                m_SubscribedTopic = m_CmdVelTopic;
                m_Ros.Subscribe<TwistMsg>(m_SubscribedTopic, OnCmdVel);
            }
        }

        void OnDestroy()
        {
            // ROSConnection 은 UnityEngine.Object 라 == 가 오버로드되어 있다. ?. 를 쓰지 않는다.
            if (m_SubscribedTopic != null && m_Ros != null)
            {
                m_Ros.Unsubscribe(m_SubscribedTopic);
            }
        }

        void OnDisable()
        {
            if (!HasPhysicsChassis) return;
            foreach (WheelCollider wheel in m_PhysicsWheels)
            {
                if (wheel == null) continue;
                wheel.motorTorque = 0f;
                wheel.brakeTorque = m_BrakeTorqueNm;
            }
        }

        void OnCmdVel(TwistMsg msg)
        {
            float speed = (float)msg.linear.x;
            float yawRate = (float)msg.angular.z;
            m_TargetLinear = float.IsFinite(speed) ? Mathf.Clamp(speed, -m_MaxLinearMps, m_MaxLinearMps) : 0f;
            m_TargetAngular = float.IsFinite(yawRate) ? yawRate : 0f;
            m_LastMessageTime = Time.timeAsDouble;
        }

        bool InputIsStale => m_LastMessageTime < 0.0
            || Time.timeAsDouble - m_LastMessageTime > m_InputTimeoutSec;

        void OnOdometry(OdometryMsg msg)
        {
            if (!isActiveAndEnabled) return;

            m_LastLiveOdometry = msg;
            // 재현 중에도 실물 값이 들어오는지는 계속 알려야 한다.
            if (m_Replaying || ApplyOdometry(msg)) LastOdometryRealtime = Time.realtimeSinceStartupAsDouble;
        }

        static bool TryReadPose(OdometryMsg msg, out Vector2 position, out float yaw)
        {
            var pose = msg.pose.pose;
            position = new Vector2((float)pose.position.x, (float)pose.position.y);
            yaw = 0f;
            var q = pose.orientation;
            double norm = q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w;
            if (!float.IsFinite(position.x) || !float.IsFinite(position.y)
                || !double.IsFinite(norm) || norm < 1e-12) return false;

            yaw = (float)System.Math.Atan2(2 * (q.w * q.z + q.x * q.y),
                norm - 2 * (q.y * q.y + q.z * q.z)) * Mathf.Rad2Deg;
            return true;
        }

        bool ApplyOdometry(OdometryMsg msg)
        {
            if (!TryReadPose(msg, out Vector2 position, out float yaw)) return false;
            if (!m_HasOdometryOrigin)
            {
                m_OdometryOrigin = position;
                m_OdometryOriginYaw = yaw;
                m_HasOdometryOrigin = true;
                Debug.Log($"[ToyFactory] LIMO odometry: first pose received on {m_SubscribedTopic}.", this);
            }

            Vector2 delta = position - m_OdometryOrigin;
            Quaternion originToHeading = Quaternion.Euler(0f, m_OdometryOriginYaw, 0f);
            Vector3 offset = originToHeading * new Vector3(-delta.y, 0f, delta.x);
            Vector3 nextPosition = m_SceneOrigin.position + m_SceneOrigin.rotation * offset;
            Quaternion nextRotation = m_SceneOrigin.rotation
                * Quaternion.Euler(0f, m_OdometryOriginYaw - yaw, 0f);
            SetChassisPose(nextPosition, nextRotation);

            float speed = (float)msg.twist.twist.linear.x;
            float yawRate = (float)msg.twist.twist.angular.z;
            LinearMps = float.IsFinite(speed) ? speed : 0f;
            m_OdometryAngularRadps = float.IsFinite(yawRate) ? yawRate : 0f;
            m_LastMessageTime = Time.timeAsDouble;
            return true;
        }

        public void BeginReplay()
        {
            if (m_Replaying) return;
            m_Replaying = true;
            m_LiveOrigin = (m_HasOdometryOrigin, m_OdometryOrigin, m_OdometryOriginYaw);
            // 녹화의 출발점을 받기 전에는 어디에 놓을지 알 수 없다.
            m_HasOdometryOrigin = false;
        }

        /// <summary>녹화의 첫 위치. 씬의 출발점에 해당한다</summary>
        public void SetReplayOrigin(OdometryMsg msg)
        {
            if (!m_Replaying || !TryReadPose(msg, out Vector2 position, out float yaw)) return;
            m_OdometryOrigin = position;
            m_OdometryOriginYaw = yaw;
            m_HasOdometryOrigin = true;
        }

        public void ShowReplayOdometry(OdometryMsg msg)
        {
            if (m_FollowOdometry && m_Replaying && m_HasOdometryOrigin && isActiveAndEnabled) ApplyOdometry(msg);
        }

        /// <summary>실시간의 출발점을 되살리고 마지막 실물 위치로 옮긴다</summary>
        public void EndReplay()
        {
            if (!m_Replaying) return;
            m_Replaying = false;
            (m_HasOdometryOrigin, m_OdometryOrigin, m_OdometryOriginYaw) = m_LiveOrigin;
            if (m_FollowOdometry && m_LastLiveOdometry != null) ApplyOdometry(m_LastLiveOdometry);
        }

        /// <summary>씬에서 odometry 를 따라가는 LIMO. 없으면 null</summary>
        public static LimoDriver FindFollowingOdometry()
        {
            foreach (LimoDriver limo in FindObjectsByType<LimoDriver>(FindObjectsInactive.Exclude))
            {
                if (limo.FollowsOdometry) return limo;
            }
            return null;
        }

        [ContextMenu("Log Odometry Alignment")]
        void LogOdometryAlignment()
        {
            if (!m_HasOdometryOrigin || InputIsStale)
            {
                Debug.LogWarning("[ToyFactory] LIMO odometry: no recent pose to compare.", this);
                return;
            }

            Vector3 displacement = Quaternion.Inverse(m_SceneOrigin.rotation)
                * (transform.position - m_SceneOrigin.position);
            float heading = Vector3.SignedAngle(m_SceneOrigin.rotation * Vector3.forward,
                transform.forward, Vector3.up);
            Debug.Log($"[ToyFactory] LIMO odometry from start: forward {displacement.z:F3} m, "
                + $"right {displacement.x:F3} m, heading right {heading:F1} deg.", this);
        }

        void Update()
        {
            if (m_FollowOdometry)
            {
                if (InputIsStale) LinearMps = 0f;
                SpinWheels(-LinearMps, Time.deltaTime);
                return;
            }
            if (m_PhysicsDrive) return;
            bool stale = InputIsStale;

            LinearMps = stale ? 0f : m_TargetLinear;

            float dt = Time.deltaTime;
            if (dt <= 0f) return;

            SteerToward(stale ? 0f : DesiredSteerDeg(LinearMps), dt);
            Move(dt);
            SpinWheels(LinearMps, dt);
        }

        /// <summary>받은 각속도를 내려면 얼마나 꺾어야 하는지.</summary>
        float DesiredSteerDeg(float speed)
        {
            // 속도가 거의 0 이면 아커만은 방향을 바꿀 수 없다. 바퀴만 헛돌 뿐이라 0 으로 둔다.
            if (Mathf.Abs(speed) < 0.01f || m_TargetAngular == 0f) return 0f;

            float curvature = m_TargetAngular / speed;
            // 조향 제한은 회전 중심에 가까운 실제 앞바퀴에 적용한다.
            float maxCurvature = 1f / (m_WheelBaseM / Mathf.Tan(m_MaxSteerDeg * Mathf.Deg2Rad) + m_TrackM * 0.5f);
            return Mathf.Atan(m_WheelBaseM * Mathf.Clamp(curvature, -maxCurvature, maxCurvature)) * Mathf.Rad2Deg;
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
            SetChassisPose(nextPosition, nextRotation);
        }

        void SetChassisPose(Vector3 nextPosition, Quaternion nextRotation)
        {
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

            SetHinge(0, WheelSteerDeg(0));
            SetHinge(1, WheelSteerDeg(1));
        }

        float WheelSteerDeg(int index)
        {
            if (index >= 2) return 0f;
            float tan = Mathf.Tan(m_SteerDeg * Mathf.Deg2Rad);
            float lateral = (index == 0 ? -1f : 1f) * m_TrackM * 0.5f;
            return Mathf.Atan(tan / (1f + lateral * tan / m_WheelBaseM)) * Mathf.Rad2Deg;
        }

        bool InitializePhysics()
        {
            if (GetComponentInChildren<ArticulationBody>() != null || m_WheelVisuals.Length != 4
                || System.Array.Exists(m_WheelVisuals, wheel => wheel == null)
                || m_WheelBaseM <= 0f || m_WheelRadiusM <= 0f)
            {
                Debug.LogError("[ToyFactory] LIMO 물리 주행에는 ArticulationBody가 없는 차체와 바퀴 4개가 필요합니다.", this);
                return false;
            }

            m_Chassis = GetComponent<Rigidbody>();
            if (m_Chassis == null) m_Chassis = gameObject.AddComponent<Rigidbody>();
            m_Chassis.mass = m_ChassisMassKg;
            m_Chassis.isKinematic = false;
            m_Chassis.useGravity = true;
            m_Chassis.interpolation = RigidbodyInterpolation.Interpolate;
            m_Chassis.collisionDetectionMode = CollisionDetectionMode.ContinuousDynamic;
            m_Chassis.centerOfMass = new Vector3(0f, 0.06f, 0f);

            const float suspensionTravel = 0.015f;
            // 바퀴당 정하중에서 서스펜션이 정상 길이만큼 눌렸을 때 메시 중심과 맞춘다.
            float springRate = m_ChassisMassKg * Physics.gravity.magnitude / (4f * suspensionTravel * 0.25f);
            m_PhysicsWheels = new WheelCollider[4];
            m_MeshRotations = new Quaternion[4];
            for (int i = 0; i < m_PhysicsWheels.Length; i++)
            {
                Transform visual = m_WheelVisuals[i];
                m_MeshRotations[i] = Quaternion.Inverse(transform.rotation) * visual.rotation;
                var mount = new GameObject(visual.name + " Collider");
                mount.transform.SetParent(transform, false);
                mount.transform.localPosition = transform.InverseTransformPoint(visual.position)
                    + Vector3.up * (suspensionTravel * 0.75f);
                WheelCollider wheel = mount.AddComponent<WheelCollider>();
                wheel.radius = m_WheelRadiusM;
                wheel.mass = 0.25f;
                wheel.wheelDampingRate = 0.005f;
                wheel.suspensionDistance = suspensionTravel;
                wheel.suspensionSpring = new JointSpring { spring = springRate, damper = 80f, targetPosition = 0.5f };
                wheel.brakeTorque = m_BrakeTorqueNm;
                m_PhysicsWheels[i] = wheel;
            }
            m_PhysicsWheels[0].ConfigureVehicleSubsteps(1f, 8, 4);
            return true;
        }

        bool HasPhysicsChassis => !m_FollowOdometry && m_PhysicsDrive
            && m_Chassis != null && m_PhysicsWheels != null && m_PhysicsWheels.Length > 0;

        void FixedUpdate()
        {
            if (!HasPhysicsChassis) return;

            float target = InputIsStale ? 0f : m_TargetLinear;
            LinearMps = Vector3.Dot(m_Chassis.linearVelocity, transform.forward);
            m_SteerDeg = Mathf.MoveTowards(m_SteerDeg, DesiredSteerDeg(target),
                m_SteerRateDegPerSec * Time.fixedDeltaTime);
            float curvature = Mathf.Tan(m_SteerDeg * Mathf.Deg2Rad) / m_WheelBaseM;
            for (int i = 0; i < m_PhysicsWheels.Length; i++)
            {
                WheelCollider wheel = m_PhysicsWheels[i];
                wheel.steerAngle = -WheelSteerDeg(i);
                if (Mathf.Abs(target) < 0.01f)
                {
                    wheel.motorTorque = 0f;
                    wheel.brakeTorque = m_BrakeTorqueNm;
                    continue;
                }

                Vector3 forward = transform.rotation * Quaternion.Euler(0f, wheel.steerAngle, 0f) * Vector3.forward;
                float lateral = wheel.transform.localPosition.x;
                float frontOffset = i < 2 ? m_WheelBaseM : 0f;
                Vector2 pathFactor = new Vector2(1f + curvature * lateral, curvature * frontOffset);
                float targetWheelSpeed = target * pathFactor.magnitude;
                float speed = Vector3.Dot(m_Chassis.GetPointVelocity(wheel.transform.position), forward);
                wheel.brakeTorque = 0f;
                wheel.motorTorque = wheel.isGrounded
                    ? Mathf.Clamp((targetWheelSpeed - speed) * 0.6f, -m_MaxWheelTorqueNm, m_MaxWheelTorqueNm)
                    : 0f;
            }
        }

        void LateUpdate()
        {
            if (!HasPhysicsChassis) return;
            for (int i = 0; i < m_PhysicsWheels.Length; i++)
            {
                m_PhysicsWheels[i].GetWorldPose(out Vector3 position, out Quaternion rotation);
                m_WheelVisuals[i].SetPositionAndRotation(position, rotation * m_MeshRotations[i]);
            }
        }

        public void EnablePhysicsDrive() => m_PhysicsDrive = true;

        void SetHinge(int index, float degrees)
        {
            if (index >= m_SteeringHinges.Length) return;
            Transform hinge = m_SteeringHinges[index];
            if (hinge == null) return;
            if (hinge.GetComponent<ArticulationBody>() != null) return;
            // ROS 의 + 는 왼쪽, Unity y 축에서는 음의 회전이다.
            hinge.localRotation = Quaternion.Euler(0f, -degrees, 0f);
        }

        void SpinWheels(float speedMps, float dt)
        {
            if (m_WheelRadiusM <= 0f || speedMps == 0f) return;

            float spinDeg = speedMps / m_WheelRadiusM * Mathf.Rad2Deg * dt;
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
