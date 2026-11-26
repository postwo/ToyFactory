using UnityEngine;

namespace ToyFactory.Factory
{
    /// <summary>
    /// 들고 있는 동안 로봇의 부착 지점을 따라가는 상자.
    /// 프리팹 인스턴스에서는 부모를 바꾸지 못하는 경우가 있어 위치를 맞추는 방식을 쓴다.
    /// </summary>
    public class FollowingCargo : ICargo
    {
        readonly Transform m_Box;
        readonly Transform m_AttachPoint;
        readonly Transform m_Robot;
        bool m_Carried;

        public FollowingCargo(Transform box, Transform attachPoint, Transform robot)
        {
            m_Box = box;
            m_AttachPoint = attachPoint;
            m_Robot = robot;
        }

        public void Grab()
        {
            m_Carried = true;
            Follow();
        }

        public void PlaceAt(Vector3 position, float yaw)
        {
            m_Carried = false;
            m_Box.localPosition = position;
            m_Box.localRotation = Quaternion.Euler(0f, yaw, 0f);
        }

        /// <summary>애니메이션이 부착 지점을 움직인 뒤에 부른다</summary>
        public void Follow()
        {
            if (m_Carried) m_Box.SetPositionAndRotation(m_AttachPoint.position, m_Robot.rotation);
        }
    }
}
