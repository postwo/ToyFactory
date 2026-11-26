using System;
using UnityEngine;

namespace ToyFactory.Arm
{
    /// <summary>
    /// 열림 정도(%, 100 열림)를 손가락 위치로 바꾼다. 값이 띄엄띄엄 들어와도 끊겨 보이지 않게 일정한 속도로 따라간다.
    /// </summary>
    public class GripperMotion
    {
        readonly IGripperFingers m_Fingers;
        readonly float m_ClosedOffset;
        readonly float m_OpenOffset;
        readonly float m_PercentPerSecond;
        float m_Target;

        public GripperMotion(IGripperFingers fingers, float closedOffset, float openOffset,
            float percentPerSecond, float startPercent = 100f)
        {
            m_Fingers = fingers ?? throw new ArgumentNullException(nameof(fingers));
            if (openOffset < closedOffset) throw new ArgumentException("열린 위치가 닫힌 위치보다 좁습니다", nameof(openOffset));
            if (percentPerSecond <= 0f) throw new ArgumentOutOfRangeException(nameof(percentPerSecond));
            m_ClosedOffset = closedOffset;
            m_OpenOffset = openOffset;
            m_PercentPerSecond = percentPerSecond;
            Percent = m_Target = Mathf.Clamp(startPercent, 0f, 100f);
        }

        public float Percent { get; private set; }

        public void SetTarget(float percent)
        {
            // 깨진 값이 들어오면 손가락이 사라지므로 버린다.
            if (float.IsNaN(percent) || float.IsInfinity(percent)) return;

            m_Target = Mathf.Clamp(percent, 0f, 100f);
        }

        public void Tick(float deltaTime)
        {
            if (Percent == m_Target) return;

            Percent = Mathf.MoveTowards(Percent, m_Target, m_PercentPerSecond * deltaTime);
            m_Fingers.SetOffset(Mathf.Lerp(m_ClosedOffset, m_OpenOffset, Percent / 100f));
        }
    }
}
