namespace ToyFactory.Twin
{
    public enum LatencyMode
    {
        /// <summary>두 PC 의 시계를 못 맞춘 상태. 최근 최솟값보다 늘어난 만큼만 안다</summary>
        Jitter,

        /// <summary>두 PC 의 시계를 맞춘 상태. (받은 시각 - 보낸 시각)이 실제 지연이다</summary>
        Absolute,
    }

    /// <summary>(받은 시각 - 보낸 시각)을 모아 최근 최대 지연(ms)을 낸다</summary>
    public sealed class LatencyMeter
    {
        readonly SlidingMax m_Recent;

        // 최솟값은 부호를 뒤집은 값의 최댓값으로 구한다.
        readonly SlidingMax m_NegatedBaseline;

        public LatencyMeter(LatencyMode mode, double windowSec, double baselineSec)
        {
            Mode = mode;
            m_Recent = new SlidingMax(windowSec);
            m_NegatedBaseline = new SlidingMax(baselineSec);
        }

        public LatencyMode Mode { get; }

        public void Add(double now, float rawMs)
        {
            m_Recent.Add(now, rawMs);
            m_NegatedBaseline.Add(now, -rawMs);
        }

        /// <summary>최근 값이 없으면 null</summary>
        public float? Read(double now)
        {
            float? recent = m_Recent.Read(now);
            if (recent == null || Mode == LatencyMode.Absolute) return recent;
            return recent + m_NegatedBaseline.Read(now);
        }

        public void Clear()
        {
            m_Recent.Clear();
            m_NegatedBaseline.Clear();
        }
    }
}
