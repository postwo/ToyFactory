using System;

namespace ToyFactory.Twin
{
    /// <summary>
    /// 새 목표를 넣기 직전에 "이전 목표"와 "실제 각도"의 차이를 모은다.
    /// 값은 모두 도(deg)이고, 모르는 값은 NaN 이다.
    /// </summary>
    public sealed class JointErrorMeter
    {
        readonly float m_MovingThresholdDeg;
        readonly SlidingMax[] m_Joints;
        readonly SlidingMax m_Moving;

        /// <param name="movingThresholdDeg">목표가 이보다 크게 바뀌면 팔이 움직이는 중으로 본다</param>
        public JointErrorMeter(int jointCount, double windowSec, float movingThresholdDeg)
        {
            m_MovingThresholdDeg = movingThresholdDeg;
            m_Joints = new SlidingMax[jointCount];
            for (int i = 0; i < jointCount; i++) m_Joints[i] = new SlidingMax(windowSec);
            m_Moving = new SlidingMax(windowSec);
        }

        public int JointCount => m_Joints.Length;

        public void Add(double now, float[] previousTargetDeg, float[] actualDeg, float[] nextTargetDeg)
        {
            // 한 관절이라도 움직이라는 명령이면 팔 전체가 움직이는 중이다.
            bool moving = false;
            for (int i = 0; i < m_Joints.Length; i++)
            {
                // NaN 과의 비교는 항상 false 라 모르는 값은 움직임으로 세지 않는다.
                if (Math.Abs(nextTargetDeg[i] - previousTargetDeg[i]) > m_MovingThresholdDeg) moving = true;
            }

            for (int i = 0; i < m_Joints.Length; i++)
            {
                float error = Math.Abs(previousTargetDeg[i] - actualDeg[i]);
                if (float.IsNaN(error) || float.IsInfinity(error)) continue;
                m_Joints[i].Add(now, error);
                if (moving) m_Moving.Add(now, error);
            }
        }

        /// <summary>관절의 최근 최대 오차. 값이 없으면 null</summary>
        public float? Joint(double now, int index) => m_Joints[index].Read(now);

        /// <summary>움직이는 동안의 최근 최대 오차. 움직이지 않았으면 null</summary>
        public float? MovingMax(double now) => m_Moving.Read(now);

        public void Clear()
        {
            foreach (SlidingMax joint in m_Joints) joint.Clear();
            m_Moving.Clear();
        }
    }
}
