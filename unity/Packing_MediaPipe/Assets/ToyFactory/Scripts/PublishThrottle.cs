// 발행 주기를 지키는 순수 C# 클래스. Unity 없이 시험할 수 있도록 시간을 밖에서 받는다.
namespace ToyFactory.Robot
{
    public sealed class PublishThrottle
    {
        readonly float m_IntervalSec;
        float m_NextTimeSec;

        /// <param name="hz">초당 발행 횟수. 0 이하면 발행하지 않는다</param>
        public PublishThrottle(float hz)
        {
            m_IntervalSec = hz > 0f ? 1f / hz : float.PositiveInfinity;
        }

        /// <summary>발행할 때가 되었으면 true 를 돌려주고 다음 시각을 정한다</summary>
        public bool TryAcquire(float nowSec)
        {
            if (float.IsPositiveInfinity(m_IntervalSec) || nowSec < m_NextTimeSec) return false;
            m_NextTimeSec = nowSec + m_IntervalSec;
            return true;
        }
    }
}
