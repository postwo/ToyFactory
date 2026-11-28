using System;
using System.Collections.Generic;

namespace ToyFactory.Perception
{
    /// <summary>보여야 하는데 연속으로 안 보인 횟수를 세어 치운 과일인지 판단한다.</summary>
    public class AbsenceTracker
    {
        readonly int m_Limit;
        readonly Dictionary<string, int> m_Misses = new Dictionary<string, int>();

        /// <param name="limit">이 횟수만큼 연속으로 안 보이면 치운 것으로 본다. 가림이나 인식 실패를 걸러야 해서 1보다 크게 둔다</param>
        public AbsenceTracker(int limit)
        {
            if (limit < 1) throw new ArgumentOutOfRangeException(nameof(limit));
            m_Limit = limit;
        }

        /// <param name="seen">이번 인식 결과에 있었는가</param>
        /// <param name="expected">카메라 화면에 보여야 하는 곳인가</param>
        /// <returns>치운 것으로 판단하면 true</returns>
        public bool Observe(string key, bool seen, bool expected)
        {
            // 보였거나 볼 수 없는 곳이면 지금까지의 횟수는 근거가 되지 않는다.
            if (seen || !expected)
            {
                m_Misses.Remove(key);
                return false;
            }

            m_Misses.TryGetValue(key, out int misses);
            if (++misses < m_Limit)
            {
                m_Misses[key] = misses;
                return false;
            }

            m_Misses.Remove(key);
            return true;
        }
    }
}
