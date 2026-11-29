// 디지털트윈 동기화 값(/twin/metrics, std_msgs/String JSON)을 대시보드에 보낸다.
//
// 지연은 "PC 2 의 fr5_joint_bridge 가 메시지를 만든 시각 → Unity 가 받은 시각"이다.
// 로봇에서 값을 읽는 시간과 화면을 그리는 시간은 들어가지 않는다.
// 관절 오차는 실물과의 차이가 아니라 Unity 모델이 받은 목표를 따라가지 못한 정도다.
using RosMessageTypes.Std;
using ToyFactory.Twin;
using Unity.Robotics.ROSTCPConnector;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/Twin Metrics Publisher")]
    public class TwinMetricsPublisher : MonoBehaviour
    {
        [Header("ROS")]
        [SerializeField] string m_Topic = RosTopics.TwinMetrics;

        [Tooltip("발행 주기(Hz)")]
        [SerializeField] float m_PublishHz = 2f;

        [Header("대상 (비워 두면 씬에서 찾는다)")]
        [SerializeField] Fr5JointStateSubscriber m_Joints;
        [SerializeField] Fr5GripperSubscriber m_Gripper;
        [Tooltip("Follow Odometry 가 켜진 LIMO")]
        [SerializeField] LimoDriver m_Limo;

        [Header("측정")]
        [Tooltip("PC 2 와 Unity PC 의 시계를 맞춘 것을 확인했을 때만 Absolute 로 바꾼다")]
        [SerializeField] LatencyMode m_LatencyMode = LatencyMode.Jitter;

        [Tooltip("최댓값을 보는 시간(초)")]
        [SerializeField] float m_WindowSec = 2f;

        [Tooltip("Jitter 방식에서 기준(최솟값)을 찾는 시간(초)")]
        [SerializeField] float m_BaselineSec = 60f;

        [Tooltip("목표가 이 각도(도)보다 크게 바뀌면 움직이는 중으로 본다")]
        [SerializeField] float m_MovingThresholdDeg = 0.05f;

        ROSConnection m_Ros;
        PublishThrottle m_Throttle;
        LatencyMeter m_Latency;
        JointErrorMeter m_Errors;

        void Start()
        {
            if (m_Joints == null) m_Joints = FindAnyObjectByType<Fr5JointStateSubscriber>();
            if (m_Gripper == null) m_Gripper = FindAnyObjectByType<Fr5GripperSubscriber>();
            if (m_Limo == null) m_Limo = LimoDriver.FindFollowingOdometry();
            WarnIfMissing(m_Joints, nameof(Fr5JointStateSubscriber));
            WarnIfMissing(m_Gripper, nameof(Fr5GripperSubscriber));
            WarnIfMissing(m_Limo, "Follow Odometry 가 켜진 LimoDriver");

            m_Latency = new LatencyMeter(m_LatencyMode, m_WindowSec, m_BaselineSec);
            m_Errors = new JointErrorMeter(Fr5JointStateSubscriber.JointCount, m_WindowSec, m_MovingThresholdDeg);
            m_Throttle = new PublishThrottle(m_PublishHz);
            if (m_Joints != null) m_Joints.Applied += OnJointsApplied;

            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.RegisterPublisher<StringMsg>(m_Topic);
        }

        void OnDestroy()
        {
            if (m_Joints != null) m_Joints.Applied -= OnJointsApplied;
        }

        void Update()
        {
            if (m_Ros == null || !m_Throttle.TryAcquire(Time.unscaledTime)) return;
            m_Ros.Publish(m_Topic, new StringMsg(TwinMetricsJson.Write(Collect(Time.realtimeSinceStartupAsDouble))));
        }

        void OnJointsApplied(JointApplication applied)
        {
            double now = Time.realtimeSinceStartupAsDouble;
            if (applied.DelayMs.HasValue) m_Latency.Add(now, applied.DelayMs.Value);
            m_Errors.Add(now, applied.PreviousTargetDeg, applied.ActualDeg, applied.NextTargetDeg);
        }

        TwinMetrics Collect(double now)
        {
            var errors = new float?[m_Errors.JointCount];
            for (int i = 0; i < errors.Length; i++) errors[i] = m_Errors.Joint(now, i);

            return new TwinMetrics
            {
                LatencyMs = m_Latency.Read(now),
                LatencyMode = m_Latency.Mode,
                JointErrorMovingMaxDeg = m_Errors.MovingMax(now),
                JointErrorsDeg = errors,
                JointInputAgeSec = m_Joints != null ? Age(now, m_Joints.LastReceivedRealtime) : null,
                GripperInputAgeSec = m_Gripper != null ? Age(now, m_Gripper.LastReceivedRealtime) : null,
                LimoInputAgeSec = m_Limo != null ? Age(now, m_Limo.LastOdometryRealtime) : null,
            };
        }

        static float? Age(double now, double? receivedAt) =>
            receivedAt.HasValue ? (float?)(float)(now - receivedAt.Value) : null;

        void WarnIfMissing(Object target, string what)
        {
            if (target == null)
                Debug.LogWarning($"[ToyFactory] {what} 를 찾지 못해 그 값은 비워서 보냅니다.", this);
        }
    }
}
