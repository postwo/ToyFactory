using System;
using UnityEngine;

namespace ToyFactory.Arm
{
    /// <summary>ArticulationBody 회전 관절. 현재 각도와 드라이브 목표를 함께 맞춘다</summary>
    public class ArticulationArmJoint : IArmJoint
    {
        readonly ArticulationBody m_Body;

        public ArticulationArmJoint(ArticulationBody body)
        {
            m_Body = body != null ? body : throw new ArgumentNullException(nameof(body));
        }

        public void Snap(float degrees)
        {
            // 목표만 바꾸면 시작할 때 팔이 휘둘러 지나가며 주변 물체를 친다.
            ArticulationDrive drive = m_Body.xDrive;
            drive.target = degrees;
            m_Body.xDrive = drive;
            m_Body.jointPosition = new ArticulationReducedSpace(degrees * Mathf.Deg2Rad);
            m_Body.jointVelocity = new ArticulationReducedSpace(0f);
        }
    }
}
