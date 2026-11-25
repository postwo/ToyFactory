// 초기 시점에서의 오프셋을 카메라 위치·회전으로 바꾸는 순수 C# 클래스.
// rosbridge 는 인증이 없어 아무 값이나 들어올 수 있으므로 여기서 범위를 다시 제한한다.
using UnityEngine;

namespace ToyFactory.Robot
{
    /// <summary>카메라가 벗어날 수 있는 범위</summary>
    [System.Serializable]
    public struct OrbitLimits
    {
        public float minPitchDeg;
        public float maxPitchDeg;
        [Tooltip("확대 단계의 최대 절댓값. 1 단계는 거리 절반(또는 두 배)")]
        public float maxZoom;
        public float maxPanM;
    }

    public sealed class OrbitCameraRig
    {
        readonly Vector3 m_Pivot;
        readonly float m_HomeYawDeg;
        readonly float m_HomePitchDeg;
        readonly float m_HomeDistance;
        readonly OrbitLimits m_Limits;

        /// <param name="pivotDistance">초기 위치에서 정면으로 이 거리에 있는 점을 중심으로 돈다</param>
        public OrbitCameraRig(Vector3 homePosition, Quaternion homeRotation, float pivotDistance, OrbitLimits limits)
        {
            Vector3 euler = homeRotation.eulerAngles;
            m_HomePitchDeg = Mathf.DeltaAngle(0f, euler.x);
            m_HomeYawDeg = euler.y;
            m_HomeDistance = pivotDistance;
            m_Pivot = homePosition + homeRotation * Vector3.forward * pivotDistance;
            m_Limits = limits;
        }

        public void Solve(float yawDeg, float pitchDeg, float zoom, float panRightM, float panUpM,
                          out Vector3 position, out Quaternion rotation)
        {
            float pitch = Mathf.Clamp(m_HomePitchDeg + Finite(pitchDeg), m_Limits.minPitchDeg, m_Limits.maxPitchDeg);
            rotation = Quaternion.Euler(pitch, m_HomeYawDeg + Finite(yawDeg), 0f);

            float distance = m_HomeDistance * Mathf.Pow(2f, -Mathf.Clamp(Finite(zoom), -m_Limits.maxZoom, m_Limits.maxZoom));
            var offset = new Vector3(
                Mathf.Clamp(Finite(panRightM), -m_Limits.maxPanM, m_Limits.maxPanM),
                Mathf.Clamp(Finite(panUpM), -m_Limits.maxPanM, m_Limits.maxPanM),
                -distance);
            position = m_Pivot + rotation * offset;
        }

        static float Finite(float value) => float.IsNaN(value) || float.IsInfinity(value) ? 0f : value;
    }
}
