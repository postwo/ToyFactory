using System.Collections.Generic;
using UnityEngine;

namespace ToyFactory.Arm
{
    /// <summary>팔 자세 하나. 베이스 쪽 관절부터 도 단위</summary>
    [CreateAssetMenu(menuName = "ToyFactory/Arm Pose")]
    public class ArmPose : ScriptableObject
    {
        [SerializeField] float[] m_JointsDeg;

        public IReadOnlyList<float> JointsDeg => m_JointsDeg;
    }
}
