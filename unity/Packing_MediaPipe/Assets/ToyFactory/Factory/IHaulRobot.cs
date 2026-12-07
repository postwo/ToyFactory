using UnityEngine;

namespace ToyFactory.Factory
{
    /// <summary>작업 순서가 로봇 몸체에 요구하는 것</summary>
    public interface IHaulRobot
    {
        Vector3 Position { get; }

        void Teleport(Vector3 position, float yaw);

        /// <summary>애니메이션을 처음부터 한 번 재생한다</summary>
        void Play(string state);

        /// <summary>이동하는 동안 애니메이션이 끊기지 않게 한다</summary>
        void KeepPlaying(string state);

        /// <summary>목표로 최대 maxDistance 만큼 간다. 도착하면 true</summary>
        bool MoveTowards(Vector3 target, float maxDistance);

        /// <summary>목표 방향으로 최대 maxDegrees 만큼 돈다. 다 돌았으면 true</summary>
        bool TurnTowards(float yaw, float maxDegrees);
    }

    /// <summary>옮기는 상자</summary>
    public interface ICargo
    {
        void Grab();

        void PlaceAt(Vector3 position, float yaw);
    }
}
