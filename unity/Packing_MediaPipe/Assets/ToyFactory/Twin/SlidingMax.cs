using System.Collections.Generic;

namespace ToyFactory.Twin
{
    /// <summary>최근 일정 시간 안의 최댓값. 시간은 밖에서 받는다</summary>
    public sealed class SlidingMax
    {
        readonly double m_WindowSec;
        readonly Queue<(double time, float value)> m_Samples = new Queue<(double, float)>();

        public SlidingMax(double windowSec)
        {
            m_WindowSec = windowSec;
        }

        public void Add(double now, float value)
        {
            m_Samples.Enqueue((now, value));
            Trim(now);
        }

        /// <summary>창 안에 값이 없으면 null</summary>
        public float? Read(double now)
        {
            Trim(now);
            float? max = null;
            foreach (var sample in m_Samples)
            {
                if (max == null || sample.value > max.Value) max = sample.value;
            }
            return max;
        }

        public void Clear() => m_Samples.Clear();

        void Trim(double now)
        {
            while (m_Samples.Count > 0 && now - m_Samples.Peek().time > m_WindowSec) m_Samples.Dequeue();
        }
    }
}
