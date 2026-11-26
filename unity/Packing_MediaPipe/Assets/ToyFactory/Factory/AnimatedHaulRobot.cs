using UnityEngine;

namespace ToyFactory.Factory
{
    /// <summary>Transform 과 Animator 로 만든 로봇 몸체</summary>
    public class AnimatedHaulRobot : IHaulRobot
    {
        readonly Transform m_Body;
        readonly Animator m_Animator;
        readonly float m_CrossFadeSeconds;

        public AnimatedHaulRobot(Transform body, Animator animator, float crossFadeSeconds)
        {
            m_Body = body;
            m_Animator = animator;
            m_CrossFadeSeconds = crossFadeSeconds;

            // 에셋 클립의 이벤트는 원본 에셋 스크립트용이다. 순서는 HaulSequence 가 정하므로 보내지 않는다.
            if (m_Animator != null) m_Animator.fireEvents = false;
        }

        public Vector3 Position => m_Body.localPosition;

        public void Teleport(Vector3 position, float yaw)
        {
            m_Body.localPosition = position;
            m_Body.localRotation = Quaternion.Euler(0f, yaw, 0f);
        }

        public void Play(string state) => m_Animator.CrossFadeInFixedTime(state, m_CrossFadeSeconds, 0, 0f);

        public void KeepPlaying(string state)
        {
            if (m_Animator.IsInTransition(0)) return;

            // 반복 설정이 없는 클립은 끝나면 처음부터 다시 재생한다.
            AnimatorStateInfo info = m_Animator.GetCurrentAnimatorStateInfo(0);
            if (!info.IsName(state) || info.normalizedTime >= 1f)
            {
                m_Animator.Play(state, 0, 0f);
            }
        }

        public bool MoveTowards(Vector3 target, float maxDistance)
        {
            m_Body.localPosition = Vector3.MoveTowards(m_Body.localPosition, target, maxDistance);
            return (target - m_Body.localPosition).sqrMagnitude < 0.0001f;
        }

        public bool TurnTowards(float yaw, float maxDegrees)
        {
            Quaternion target = Quaternion.Euler(0f, yaw, 0f);
            m_Body.localRotation = Quaternion.RotateTowards(m_Body.localRotation, target, maxDegrees);
            return Quaternion.Angle(m_Body.localRotation, target) < 0.5f;
        }
    }
}
