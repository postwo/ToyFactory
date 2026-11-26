using System;
using System.Collections.Generic;
using UnityEngine;

namespace ToyFactory.Factory
{
    /// <summary>
    /// 상자를 집어 옮기고 내려놓은 뒤 돌아오기를 반복하는 순서. 씬 없이 시험할 수 있게 몸체와 상자는 인터페이스로 받는다.
    /// </summary>
    public class HaulSequence
    {
        readonly IHaulRobot m_Robot;
        readonly ICargo m_Cargo;
        readonly HaulPlan m_Plan;
        readonly CargoMotionSettings m_Motion;
        readonly IEnumerator<bool> m_Steps;
        float m_DeltaTime;

        public HaulSequence(IHaulRobot robot, ICargo cargo, HaulPlan plan, CargoMotionSettings motion)
        {
            m_Robot = robot ?? throw new ArgumentNullException(nameof(robot));
            m_Cargo = cargo ?? throw new ArgumentNullException(nameof(cargo));
            m_Plan = plan != null && plan.IsValid ? plan : throw new ArgumentException("경로는 두 점 이상이어야 합니다", nameof(plan));
            m_Motion = motion != null ? motion : throw new ArgumentNullException(nameof(motion));
            m_Steps = Run();
        }

        public void Tick(float deltaTime)
        {
            m_DeltaTime = deltaTime;
            m_Steps.MoveNext();
        }

        IEnumerator<bool> Run()
        {
            while (true)
            {
                m_Robot.Teleport(m_Plan.path[0], m_Plan.workYaw);
                m_Cargo.PlaceAt(m_Plan.pickupBoxPosition, m_Plan.workYaw);

                foreach (bool step in Idle()) yield return step;
                foreach (bool step in Handle(m_Plan.load, m_Cargo.Grab)) yield return step;

                for (int i = 1; i < m_Plan.path.Length; i++)
                {
                    foreach (bool step in Drive(m_Motion.carryState, m_Plan.path[i])) yield return step;
                }

                foreach (bool step in Turn(m_Motion.carryState, m_Plan.workYaw)) yield return step;
                foreach (bool step in Handle(m_Plan.unload, () => m_Cargo.PlaceAt(m_Plan.dropBoxPosition, m_Plan.workYaw))) yield return step;
                foreach (bool step in Idle()) yield return step;

                for (int i = m_Plan.path.Length - 2; i >= 0; i--)
                {
                    foreach (bool step in Drive(m_Motion.moveState, m_Plan.path[i])) yield return step;
                }

                foreach (bool step in Turn(m_Motion.moveState, m_Plan.workYaw)) yield return step;
            }
        }

        IEnumerable<bool> Idle()
        {
            m_Robot.Play(m_Motion.idleState);
            return Wait(m_Plan.pauseSeconds);
        }

        // 싣기와 내리기는 '재생 → 넘겨주는 순간에 상자 처리 → 나머지 재생'으로 같다.
        IEnumerable<bool> Handle(CargoClip clip, Action handover)
        {
            m_Robot.Play(clip.state);
            foreach (bool step in Wait(clip.handoverSeconds)) yield return step;
            handover();
            foreach (bool step in Wait(clip.seconds - clip.handoverSeconds)) yield return step;
        }

        IEnumerable<bool> Wait(float seconds)
        {
            for (float elapsed = 0f; elapsed < seconds; elapsed += m_DeltaTime) yield return true;
        }

        // 궤도형 로봇이라 옆으로 미끄러지지 않도록 먼저 돌고 직진한다.
        IEnumerable<bool> Drive(string state, Vector3 target)
        {
            Vector3 direction = target - m_Robot.Position;
            if (direction.sqrMagnitude < 0.0001f) yield break;

            float yaw = Mathf.Atan2(direction.x, direction.z) * Mathf.Rad2Deg;
            foreach (bool step in Turn(state, yaw)) yield return step;

            while (!m_Robot.MoveTowards(target, m_Motion.moveSpeed * m_DeltaTime))
            {
                m_Robot.KeepPlaying(state);
                yield return true;
            }
        }

        IEnumerable<bool> Turn(string state, float yaw)
        {
            while (!m_Robot.TurnTowards(yaw, m_Motion.turnSpeed * m_DeltaTime))
            {
                m_Robot.KeepPlaying(state);
                yield return true;
            }
        }
    }
}
