using UnityEngine;

namespace ToyFactory.Perception
{
    /// <summary>
    /// 로봇 좌표의 점 [mm]. 축은 FR5 베이스(또는 TCP) 그대로이며 Unity 좌표가 아니다.
    /// Unity 의 Vector3 와 섞어 쓰지 않도록 따로 둔다.
    /// </summary>
    public readonly struct Vector3Mm
    {
        const double MmPerMeter = 1000.0;

        public readonly double X;
        public readonly double Y;
        public readonly double Z;

        public Vector3Mm(double x, double y, double z)
        {
            X = x;
            Y = y;
            Z = z;
        }

        public bool IsFinite => IsNumber(X) && IsNumber(Y) && IsNumber(Z);

        /// <summary>
        /// 베이스 기준 위치를 FR5 base_link 기준 Unity 좌표 [m]로 바꾼다. TCP 축의 값에는 쓰지 않는다.
        /// 화면에 놓을 때는 base_link.TransformPoint 에 넣는다.
        /// </summary>
        public Vector3 ToUnityLocal()
        {
            // 로봇은 x 앞, y 왼쪽, z 위이고 Unity 는 x 오른쪽, y 위, z 앞이다 (URDF Importer 와 같은 대응).
            return new Vector3((float)(-Y / MmPerMeter), (float)(Z / MmPerMeter), (float)(X / MmPerMeter));
        }

        /// <summary>ToUnityLocal 의 반대. FR5 base_link 기준 Unity 좌표 [m]를 베이스 좌표 [mm]로 바꾼다.</summary>
        public static Vector3Mm FromUnityLocal(Vector3 local) =>
            new Vector3Mm(local.z * MmPerMeter, -local.x * MmPerMeter, local.y * MmPerMeter);

        public static Vector3Mm operator +(Vector3Mm a, Vector3Mm b) => new Vector3Mm(a.X + b.X, a.Y + b.Y, a.Z + b.Z);

        public override string ToString() => $"({X:F1}, {Y:F1}, {Z:F1}) mm";

        static bool IsNumber(double value) => !double.IsNaN(value) && !double.IsInfinity(value);
    }
}
