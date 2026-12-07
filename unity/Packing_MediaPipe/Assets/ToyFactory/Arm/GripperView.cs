using UnityEngine;

namespace ToyFactory.Arm
{
    /// <summary>그리퍼 프리팹의 손가락 연결부</summary>
    [AddComponentMenu("ToyFactory/Gripper View")]
    public class GripperView : MonoBehaviour
    {
        [SerializeField] Transform m_LeftFinger;
        [SerializeField] Transform m_RightFinger;

        [Tooltip("0% 일 때 중심에서 손가락 중심까지(m)")]
        [SerializeField] float m_ClosedOffset;

        [Tooltip("100% 일 때 중심에서 손가락 중심까지(m)")]
        [SerializeField] float m_OpenOffset;

        [SerializeField] float m_PercentPerSecond = 200f;

        GripperMotion m_Motion;

        void Awake()
        {
            if (m_LeftFinger == null || m_RightFinger == null)
            {
                Debug.LogError($"{name}: 그리퍼 손가락 연결이 빠져 있습니다", this);
                enabled = false;
                return;
            }

            m_Motion = new GripperMotion(new TransformGripperFingers(m_LeftFinger, m_RightFinger),
                m_ClosedOffset, m_OpenOffset, m_PercentPerSecond);
        }

        /// <summary>열림 정도(%). 100 이 열림</summary>
        public void SetOpening(float percent) => m_Motion?.SetTarget(percent);

        void Update() => m_Motion?.Tick(Time.deltaTime);
    }
}
