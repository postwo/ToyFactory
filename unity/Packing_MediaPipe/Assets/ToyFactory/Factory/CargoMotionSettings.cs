using UnityEngine;

namespace ToyFactory.Factory
{
    /// <summary>모든 운반 로봇이 함께 쓰는 움직임 설정</summary>
    [CreateAssetMenu(menuName = "ToyFactory/Cargo Motion Settings")]
    public class CargoMotionSettings : ScriptableObject
    {
        [Min(0.01f)] public float moveSpeed = 0.7f;
        [Min(1f)] public float turnSpeed = 150f;
        [Min(0f)] public float crossFadeSeconds = 0.1f;

        [Header("애니메이터 상태 이름")]
        public string idleState = "Idle";
        public string moveState = "Moving";
        public string carryState = "Moving_Carry";
    }
}
