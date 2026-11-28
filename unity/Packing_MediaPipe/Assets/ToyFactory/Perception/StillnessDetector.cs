using System;
using System.Collections.Generic;

namespace ToyFactory.Perception
{
    /// <summary>
    /// 관절값이 정해 둔 시간 동안 변하지 않았는지 본다. 카메라가 손목에 있어 움직이는 중의 인식 결과는 위치가 틀린다.
    /// </summary>
    public class StillnessDetector
    {
        readonly float m_ToleranceDeg;
        readonly float m_SettleSec;
        readonly float m_MaxGapSec;

        // 직전 값이 아니라 멈추기 시작한 때의 값과 비교해야 아주 느린 움직임도 잡힌다.
        float[] m_Anchor;
        float m_AnchorTime;
        float m_LastTime;

        /// <param name="toleranceDeg">이 각도까지의 흔들림은 멈춘 것으로 본다</param>
        /// <param name="settleSec">이 시간 동안 멈춰 있어야 한다. 카메라 처리 지연보다 길게 둔다</param>
        /// <param name="maxGapSec">관절값이 이보다 오래 비면 그동안의 움직임을 모르므로 처음부터 다시 잰다</param>
        public StillnessDetector(float toleranceDeg, float settleSec, float maxGapSec)
        {
            if (!(toleranceDeg >= 0f)) throw new ArgumentOutOfRangeException(nameof(toleranceDeg));
            if (!(settleSec >= 0f)) throw new ArgumentOutOfRangeException(nameof(settleSec));
            if (!(maxGapSec > 0f)) throw new ArgumentOutOfRangeException(nameof(maxGapSec));
            m_ToleranceDeg = toleranceDeg;
            m_SettleSec = settleSec;
            m_MaxGapSec = maxGapSec;
        }

        public void Observe(IReadOnlyList<float> jointsDeg, float time)
        {
            if (jointsDeg == null) throw new ArgumentNullException(nameof(jointsDeg));

            if (m_Anchor == null || time - m_LastTime > m_MaxGapSec || Moved(jointsDeg))
            {
                // 받은 배열은 다음 수신 때 덮어써지므로 복사해 둔다.
                m_Anchor = new float[jointsDeg.Count];
                for (int i = 0; i < m_Anchor.Length; i++) m_Anchor[i] = jointsDeg[i];
                m_AnchorTime = time;
            }

            m_LastTime = time;
        }

        public bool IsStill(float now) =>
            m_Anchor != null && now - m_LastTime <= m_MaxGapSec && m_LastTime - m_AnchorTime >= m_SettleSec;

        bool Moved(IReadOnlyList<float> jointsDeg)
        {
            if (jointsDeg.Count != m_Anchor.Length) return true;

            // 부정형으로 비교해 숫자가 아닌 값은 움직인 것으로 본다.
            for (int i = 0; i < m_Anchor.Length; i++)
                if (!(Math.Abs(jointsDeg[i] - m_Anchor[i]) <= m_ToleranceDeg)) return true;
            return false;
        }
    }
}
