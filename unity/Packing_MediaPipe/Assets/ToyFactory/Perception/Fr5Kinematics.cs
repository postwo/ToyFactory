using System;
using System.Collections.Generic;

namespace ToyFactory.Perception
{
    /// <summary>
    /// FR5 관절값으로 TCP 자세를 구한다. 씬의 모델은 물리 때문에 실물보다 늦거나 처질 수 있어 관절값에서 직접 계산한다.
    /// </summary>
    public class Fr5Kinematics
    {
        public const int JointCount = 6;

        // 로봇의 고정 치수 [mm, deg]. ros/sim/fr5_mujoco/fr5.urdf 의 j1~j6 원점과 tool 원점이다.
        static readonly (double x, double y, double z, double rxDeg)[] k_Joints =
        {
            (0, 0, 0, 0), (0, 0, 152, 90), (-425, 0, 0, 0),
            (-395.01, 0, 0, 0), (0, 0, 102.1, 90), (0, 0, 102, -90),
        };
        const double FlangeZ = 100;

        readonly Vector3Mm m_ToolOffset;

        /// <param name="toolOffset">플랜지에서 본 TCP 위치. 컨트롤러의 공구 좌표계 값 (회전은 0 이어야 한다)</param>
        public Fr5Kinematics(Vector3Mm toolOffset)
        {
            if (!toolOffset.IsFinite) throw new ArgumentException("공구 좌표계 값이 숫자가 아닙니다", nameof(toolOffset));
            m_ToolOffset = toolOffset;
        }

        /// <param name="jointsDeg">컨트롤러의 j1~j6 [deg]</param>
        public CapturePose Solve(IReadOnlyList<float> jointsDeg)
        {
            if (jointsDeg == null) throw new ArgumentNullException(nameof(jointsDeg));
            if (jointsDeg.Count != JointCount) throw new ArgumentException("관절값은 6개여야 합니다", nameof(jointsDeg));

            var position = new Vector3Mm(0, 0, 0);
            double[] rotation = AboutX(0);
            for (int i = 0; i < JointCount; i++)
            {
                var joint = k_Joints[i];
                position += Rotate(rotation, new Vector3Mm(joint.x, joint.y, joint.z));
                rotation = Multiply(Multiply(rotation, AboutX(joint.rxDeg)), AboutZ(jointsDeg[i]));
            }

            position += Rotate(rotation, new Vector3Mm(0, 0, FlangeZ));
            position += Rotate(rotation, m_ToolOffset);
            // 관절값이 깨졌으면 여기에서 ArgumentException 이 난다.
            return new CapturePose(position, RotationMatrix.FromRows(rotation));
        }

        static double[] AboutX(double deg)
        {
            double c = Math.Cos(deg * Math.PI / 180.0), s = Math.Sin(deg * Math.PI / 180.0);
            return new[] { 1, 0, 0, 0, c, -s, 0, s, c };
        }

        static double[] AboutZ(double deg)
        {
            double c = Math.Cos(deg * Math.PI / 180.0), s = Math.Sin(deg * Math.PI / 180.0);
            return new[] { c, -s, 0, s, c, 0, 0, 0, 1 };
        }

        static double[] Multiply(double[] a, double[] b)
        {
            var result = new double[9];
            for (int row = 0; row < 3; row++)
                for (int column = 0; column < 3; column++)
                    for (int i = 0; i < 3; i++)
                        result[row * 3 + column] += a[row * 3 + i] * b[i * 3 + column];
            return result;
        }

        static Vector3Mm Rotate(double[] m, Vector3Mm v) => new Vector3Mm(
            m[0] * v.X + m[1] * v.Y + m[2] * v.Z,
            m[3] * v.X + m[4] * v.Y + m[5] * v.Z,
            m[6] * v.X + m[7] * v.Y + m[8] * v.Z);
    }
}
