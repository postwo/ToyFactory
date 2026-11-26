using System;
using System.Linq;
using UnityEngine;

namespace ToyFactory.Arm
{
    /// <summary>
    /// Play 를 시작할 때 팔을 정해 둔 자세로 둔다. 실물 관절값이 들어오면 그 값이 덮어쓴다.
    /// 씬의 Transform 을 돌려 저장하면 관절 0도 기준이 바뀌므로 실행 때 적용한다.
    /// </summary>
    [AddComponentMenu("ToyFactory/Arm Start Pose")]
    public class ArmStartPose : MonoBehaviour
    {
        [Tooltip("베이스 쪽 관절부터 차례로")]
        [SerializeField] ArticulationBody[] m_Joints;
        [SerializeField] ArmPose m_Pose;

        void Start() => Apply();

        public void Apply()
        {
            if (m_Pose == null || m_Pose.JointsDeg == null || m_Joints == null
                || m_Joints.Length != m_Pose.JointsDeg.Count || m_Joints.Any(joint => joint == null))
            {
                Debug.LogError($"{name}: 시작 자세의 관절 연결이 맞지 않습니다", this);
                return;
            }

            IArmJoint[] joints = Array.ConvertAll<ArticulationBody, IArmJoint>(
                m_Joints, body => new ArticulationArmJoint(body));
            new ArmPoseApplier(joints).Apply(m_Pose.JointsDeg);
        }
    }
}
