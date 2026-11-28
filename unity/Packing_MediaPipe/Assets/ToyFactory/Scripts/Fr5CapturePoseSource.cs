// 실물 FR5 의 최신 관절값(Fr5JointStateSubscriber)으로 BlockPlacer 에 촬영 자세를 알려 준다.
using ToyFactory.Perception;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/FR5 Capture Pose Source")]
    public class Fr5CapturePoseSource : CapturePoseSource
    {
        [SerializeField] Fr5JointStateSubscriber m_Joints;

        [Tooltip("컨트롤러의 공구 좌표계 2번 X, Y, Z [mm]. 손-눈 보정과 같은 기준이어야 한다")]
        [SerializeField] Vector3 m_ToolOffsetMm = new Vector3(-0.68f, -2.932f, 162.487f);

        [Tooltip("관절값이 이 시간(초)보다 오래됐으면 쓰지 않는다")]
        [SerializeField, Min(0.1f)] float m_MaxJointAgeSec = 1f;

        [Header("정지 판단")]
        [Tooltip("관절이 이 각도(도)까지 흔들리는 것은 멈춘 것으로 본다")]
        [SerializeField, Min(0f)] float m_StillToleranceDeg = 0.05f;

        [Tooltip("이 시간(초) 동안 멈춰 있어야 블록을 갱신한다. 카메라 처리 지연보다 길게 둔다")]
        [SerializeField, Min(0f)] float m_SettleSec = 1f;

        StillnessDetector m_Stillness;
        float m_ObservedTime;

        void OnEnable()
        {
            m_Stillness = new StillnessDetector(m_StillToleranceDeg, m_SettleSec, m_MaxJointAgeSec);
            m_ObservedTime = float.NaN;
        }

        // 자세 요청은 가끔 오므로, 그 사이의 움직임을 놓치지 않게 새 관절값을 매 프레임 확인한다.
        void Update()
        {
            if (m_Joints == null || m_Joints.LastActualDeg == null) return;
            if (m_Joints.LastReceivedTime == m_ObservedTime) return;

            m_ObservedTime = m_Joints.LastReceivedTime;
            m_Stillness.Observe(m_Joints.LastActualDeg, m_ObservedTime);
        }

        public override bool TryGetPose(out CapturePose pose, out string reason)
        {
            pose = default;
            if (m_Joints == null)
            {
                reason = "관절 구독 컴포넌트가 연결되지 않았습니다";
                return false;
            }

            float[] joints = m_Joints.LastActualDeg;
            if (joints == null)
            {
                reason = "실물 관절값을 아직 받지 못했습니다";
                return false;
            }

            if (Time.time - m_Joints.LastReceivedTime > m_MaxJointAgeSec)
            {
                reason = "실물 관절값이 끊겼습니다";
                return false;
            }

            if (m_Stillness == null || !m_Stillness.IsStill(Time.time))
            {
                reason = "로봇이 멈추기를 기다립니다";
                return false;
            }

            var tool = new Vector3Mm(m_ToolOffsetMm.x, m_ToolOffsetMm.y, m_ToolOffsetMm.z);
            pose = new Fr5Kinematics(tool).Solve(joints);
            reason = null;
            return true;
        }
    }
}
