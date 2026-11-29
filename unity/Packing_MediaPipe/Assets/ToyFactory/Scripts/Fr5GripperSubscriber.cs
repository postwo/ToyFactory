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

        InputWatchdog m_Watchdog;
        ROSConnection m_Ros;

        /// <summary>마지막으로 받은 시각(Time.realtimeSinceStartupAsDouble). 받은 적 없으면 null</summary>
        public double? LastReceivedRealtime { get; private set; }

        float? m_LastLivePercent;
        bool m_Replaying;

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
            m_LastLivePercent = msg.data;
            if (!m_Replaying) m_Gripper.SetOpening(msg.data);
            LastReceivedRealtime = Time.realtimeSinceStartupAsDouble;
            m_Watchdog.Received(Time.time);
        }
    }
}
