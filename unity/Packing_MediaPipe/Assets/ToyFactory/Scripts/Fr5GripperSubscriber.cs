// FR5 그리퍼 따라가기: 실물 그리퍼의 열림 정도(%, 100 열림)를 받아 모델의 손가락을 맞춘다.
//
// 발행은 ros/fr5_bridge/fr5_joint_bridge.py 가 한다 (읽기만 하고 로봇은 움직이지 않는다).
using RosMessageTypes.Std;
using ToyFactory.Arm;
using Unity.Robotics.ROSTCPConnector;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/FR5 Gripper Subscriber")]
    public class Fr5GripperSubscriber : MonoBehaviour
    {
        [Tooltip("ros/fr5_bridge/bridge.yaml 의 gripper.topic 과 같아야 한다")]
        [SerializeField] string m_Topic = RosTopics.Fr5GripperPosition;

        [Tooltip("이 시간(초) 동안 새 값이 없으면 끊김 경고를 한 번 띄운다")]
        [SerializeField] float m_InputTimeoutSec = 1f;

        [SerializeField] GripperView m_Gripper;

        [Header("튀는 0 % 거르기")]
        [Tooltip("컨트롤러는 그리퍼가 움직이기 시작할 때 위치를 잠깐 0 % 로 주기도 한다. 이 시간(초)보다 짧게 튄 0 % 는 무시한다. 0 이면 거르지 않는다")]
        [SerializeField, Min(0f)] float m_ZeroHoldSec = 1.5f;
        [Tooltip("직전 값이 이 % 보다 클 때 곧바로 0 % 가 되면 튄 값으로 의심한다. 서서히 닫히는 것은 거르지 않는다")]
        [SerializeField, Range(0f, 100f)] float m_ZeroJumpPercent = 15f;

        InputWatchdog m_Watchdog;
        ROSConnection m_Ros;

        /// <summary>마지막으로 받은 시각(Time.realtimeSinceStartupAsDouble). 받은 적 없으면 null</summary>
        public double? LastReceivedRealtime { get; private set; }

        float? m_LastLivePercent;
        bool m_Replaying;
        double? m_ZeroSince;

        /// <summary>지금 모델에 보이는 실물 그리퍼의 열림(%). 받은 적이 없거나 재현 중이면 null</summary>
        public float? LivePercent => m_Replaying ? null : m_LastLivePercent;

        public void BeginReplay() => m_Replaying = true;

        public void ShowReplay(float percent)
        {
            if (m_Gripper != null) m_Gripper.SetOpening(percent);
        }

        /// <summary>실시간으로 돌아가 마지막 실물 위치로 옮긴다</summary>
        public void EndReplay()
        {
            if (!m_Replaying) return;
            m_Replaying = false;
            if (m_LastLivePercent.HasValue) ShowReplay(m_LastLivePercent.Value);
        }

        void Start()
        {
            LastReceivedRealtime = null;
            m_LastLivePercent = null;
            m_Replaying = false;
            m_ZeroSince = null;
            if (m_Gripper == null)
            {
                Debug.LogError($"{name}: 그리퍼가 연결되지 않았습니다", this);
                enabled = false;
                return;
            }

            m_Watchdog = new InputWatchdog(m_InputTimeoutSec);
            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.Subscribe<Float32Msg>(m_Topic, OnPosition);
        }

        void OnDestroy()
        {
            if (m_Ros != null) m_Ros.Unsubscribe(m_Topic);
        }

        void Update()
        {
            if (m_Watchdog != null && m_Watchdog.JustTimedOut(Time.time))
            {
                Debug.LogWarning($"[ToyFactory] {m_Topic} 이 {m_InputTimeoutSec} 초째 들어오지 않습니다. " +
                                 "마지막 위치에 멈춥니다.", this);
            }
        }

        void OnPosition(Float32Msg msg)
        {
            double now = Time.realtimeSinceStartupAsDouble;
            LastReceivedRealtime = now;
            m_Watchdog.Received(Time.time);
            if (IsZeroGlitch(msg.data, now)) return;

            m_LastLivePercent = msg.data;
            if (!m_Replaying) m_Gripper.SetOpening(msg.data);
        }

        // 벌어져 있던 그리퍼가 한 번에 0 % 가 되면 잠시 믿지 않는다. 계속 0 % 면 실제로 닫힌 것이다.
        bool IsZeroGlitch(float percent, double now)
        {
            bool jumped = percent <= 0f && m_LastLivePercent > m_ZeroJumpPercent;
            if (jumped)
            {
                m_ZeroSince ??= now;
                if (now - m_ZeroSince < m_ZeroHoldSec) return true;
            }
            else if (m_ZeroSince is double since)
            {
                Debug.Log($"[ToyFactory] 그리퍼 위치가 {now - since:F2}초 동안 0 % 로 튀어 무시했습니다 "
                    + $"(전 {m_LastLivePercent:F0} %, 후 {percent:F0} %)", this);
            }

            m_ZeroSince = null;
            return false;
        }
    }
}
