using System;
using UnityEngine;

namespace ToyFactory.Factory
{
    /// <summary>상자를 집거나 내려놓는 애니메이션 하나</summary>
    [Serializable]
    public struct CargoClip
    {
        public string state;
        public float seconds;
        [Tooltip("상자가 로봇에 붙거나 떨어지는 시각. 에셋의 애니메이션 이벤트 시각과 같다")]
        public float handoverSeconds;

        public CargoClip(string state, float seconds, float handoverSeconds)
        {
            this.state = state;
            this.seconds = seconds;
            this.handoverSeconds = handoverSeconds;
        }
    }

    /// <summary>로봇 한 대의 작업. 위치는 모두 로봇의 부모 기준이다</summary>
    [Serializable]
    public class HaulPlan
    {
        [Tooltip("집는 자리에서 내려놓는 자리까지. 첫 점과 끝 점에서 작업한다")]
        public Vector3[] path;
        [Tooltip("작업할 때 바라보는 방향(Y 회전, 도)")]
        public float workYaw;
        public Vector3 pickupBoxPosition;
        public Vector3 dropBoxPosition;
        public CargoClip load;
        public CargoClip unload;
        public float pauseSeconds;

        public bool IsValid => path != null && path.Length >= 2;
    }
}
