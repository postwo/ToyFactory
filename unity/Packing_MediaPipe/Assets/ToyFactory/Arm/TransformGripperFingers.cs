using System;
using UnityEngine;

namespace ToyFactory.Arm
{
    /// <summary>부모의 Z 축을 따라 마주 움직이는 Transform 두 개. 모양만 움직이고 물리는 쓰지 않는다</summary>
    public class TransformGripperFingers : IGripperFingers
    {
        readonly Transform m_Left;
        readonly Transform m_Right;

        public TransformGripperFingers(Transform left, Transform right)
        {
            m_Left = left != null ? left : throw new ArgumentNullException(nameof(left));
            m_Right = right != null ? right : throw new ArgumentNullException(nameof(right));
        }

        public void SetOffset(float meters)
        {
            Place(m_Left, -meters);
            Place(m_Right, meters);
        }

        static void Place(Transform finger, float z)
        {
            Vector3 position = finger.localPosition;
            position.z = z;
            finger.localPosition = position;
        }
    }
}
