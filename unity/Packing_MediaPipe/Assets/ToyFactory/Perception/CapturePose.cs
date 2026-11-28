using UnityEngine;

namespace ToyFactory.Perception
{
    /// <summary>영상을 찍을 때의 TCP 자세 (FR5 베이스 기준)</summary>
    public readonly struct CapturePose
    {
        public readonly Vector3Mm Position;
        public readonly RotationMatrix Rotation;

        public CapturePose(Vector3Mm position, RotationMatrix rotation)
        {
            Position = position;
            Rotation = rotation;
        }
    }

    /// <summary>
    /// 지금의 촬영 자세를 알려 주는 컴포넌트. Inspector 에서 연결하려고 인터페이스 대신 추상 클래스로 둔다.
    /// </summary>
    public abstract class CapturePoseSource : MonoBehaviour
    {
        /// <param name="reason">자세를 알 수 없을 때 그 까닭</param>
        public abstract bool TryGetPose(out CapturePose pose, out string reason);
    }
}
