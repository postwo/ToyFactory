using System;
using System.Collections.Generic;

namespace ToyFactory.Arm
{
    /// <summary>관절 순서대로 자세 각도를 적용한다</summary>
    public class ArmPoseApplier
    {
        readonly IReadOnlyList<IArmJoint> m_Joints;

        public ArmPoseApplier(IReadOnlyList<IArmJoint> joints)
        {
            m_Joints = joints ?? throw new ArgumentNullException(nameof(joints));
        }

        public void Apply(IReadOnlyList<float> degrees)
        {
            if (degrees == null || degrees.Count != m_Joints.Count)
            {
                throw new ArgumentException($"관절 {m_Joints.Count}개에 맞는 각도가 필요합니다", nameof(degrees));
            }

            for (int i = 0; i < m_Joints.Count; i++) m_Joints[i].Snap(degrees[i]);
        }
    }
}
