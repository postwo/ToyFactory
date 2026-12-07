using UnityEngine;

namespace ToyFactory.Factory
{
    /// <summary>배경 운반 로봇의 씬 연결부. 보여 주기용이며 물리와 ROS 를 쓰지 않는다</summary>
    [AddComponentMenu("ToyFactory/Cargo Robot Loop")]
    public class CargoRobotLoop : MonoBehaviour
    {
        [SerializeField] Animator m_Animator;
        [Tooltip("로봇 애니메이션이 움직이는 상자 위치")]
        [SerializeField] Transform m_AttachPoint;
        [SerializeField] Transform m_Box;
        [SerializeField] CargoMotionSettings m_Motion;
        [SerializeField] HaulPlan m_Plan;

        HaulSequence m_Sequence;
        FollowingCargo m_Cargo;

        void Update() => Tick(Time.deltaTime);

        void LateUpdate() => FollowCargo();

        /// <summary>deltaTime 만큼 진행한다. Play 밖에서 동작을 확인할 때도 부른다</summary>
        public void Tick(float deltaTime)
        {
            if (m_Sequence == null && !TryBuild()) return;

            m_Sequence.Tick(deltaTime);
        }

        public void FollowCargo() => m_Cargo?.Follow();

        bool TryBuild()
        {
            if (m_Animator == null || m_AttachPoint == null || m_Box == null || m_Motion == null || m_Plan == null || !m_Plan.IsValid)
            {
                Debug.LogError($"{name}: 운반 로봇 연결이 빠져 있습니다", this);
                enabled = false;
                return false;
            }

            m_Cargo = new FollowingCargo(m_Box, m_AttachPoint, transform);
            var robot = new AnimatedHaulRobot(transform, m_Animator, m_Motion.crossFadeSeconds);
            m_Sequence = new HaulSequence(robot, m_Cargo, m_Plan, m_Motion);
            return true;
        }
    }
}
