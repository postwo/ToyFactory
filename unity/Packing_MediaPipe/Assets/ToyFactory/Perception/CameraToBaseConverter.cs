using System;

namespace ToyFactory.Perception
{
    /// <summary>3×3 회전 행렬</summary>
    public readonly struct RotationMatrix
    {
        const int Size = 3;
        // handeye.json 의 값은 반올림 오차가 거의 없다. 이보다 크게 어긋나면 잘못 옮겨 적은 값이다.
        const double Tolerance = 1e-3;

        readonly double[] m_Values;

        RotationMatrix(double[] values) => m_Values = values;

        /// <summary>행 우선 순서의 값 9개로 만든다 (handeye.json 의 R_tc 를 위에서부터 이어 붙인 순서).</summary>
        public static RotationMatrix FromRows(params double[] values)
        {
            if (values == null) throw new ArgumentNullException(nameof(values));
            if (values.Length != Size * Size) throw new ArgumentException("회전 행렬은 값이 9개여야 합니다", nameof(values));

            var matrix = new RotationMatrix((double[])values.Clone());
            if (!matrix.IsRotation()) throw new ArgumentException("회전 행렬이 아닙니다", nameof(values));
            return matrix;
        }

        /// <summary>
        /// FR5 의 TCP 자세 각도 [deg]. 고정축 X→Y→Z 순서 회전(R = Rz·Ry·Rx)이다.
        /// Unity 의 Quaternion.Euler 는 순서가 달라 쓰면 안 된다.
        /// </summary>
        public static RotationMatrix FromFixedXyzDegrees(double rx, double ry, double rz)
        {
            double ax = rx * Math.PI / 180.0, ay = ry * Math.PI / 180.0, az = rz * Math.PI / 180.0;
            double cx = Math.Cos(ax), sx = Math.Sin(ax);
            double cy = Math.Cos(ay), sy = Math.Sin(ay);
            double cz = Math.Cos(az), sz = Math.Sin(az);

            return FromRows(
                cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx,
                sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx,
                -sy, cy * sx, cy * cx);
        }

        public Vector3Mm Rotate(Vector3Mm v)
        {
            if (m_Values == null) throw new InvalidOperationException("초기화하지 않은 회전 행렬입니다");

            return new Vector3Mm(
                m_Values[0] * v.X + m_Values[1] * v.Y + m_Values[2] * v.Z,
                m_Values[3] * v.X + m_Values[4] * v.Y + m_Values[5] * v.Z,
                m_Values[6] * v.X + m_Values[7] * v.Y + m_Values[8] * v.Z);
        }

        /// <summary>반대 방향 회전. 회전 행렬은 전치가 역행렬이다.</summary>
        public Vector3Mm RotateInverse(Vector3Mm v)
        {
            if (m_Values == null) throw new InvalidOperationException("초기화하지 않은 회전 행렬입니다");

            return new Vector3Mm(
                m_Values[0] * v.X + m_Values[3] * v.Y + m_Values[6] * v.Z,
                m_Values[1] * v.X + m_Values[4] * v.Y + m_Values[7] * v.Z,
                m_Values[2] * v.X + m_Values[5] * v.Y + m_Values[8] * v.Z);
        }

        // 행끼리 직교하는 단위 벡터이고, 뒤집힘(반사)이 없어야 회전이다.
        bool IsRotation()
        {
            for (int a = 0; a < Size; a++)
                for (int b = a; b < Size; b++)
                {
                    double dot = 0.0;
                    for (int i = 0; i < Size; i++) dot += m_Values[a * Size + i] * m_Values[b * Size + i];
                    if (!(Math.Abs(dot - (a == b ? 1.0 : 0.0)) <= Tolerance)) return false;
                }

            double[] m = m_Values;
            double determinant = m[0] * (m[4] * m[8] - m[5] * m[7])
                - m[1] * (m[3] * m[8] - m[5] * m[6])
                + m[2] * (m[3] * m[7] - m[4] * m[6]);
            return determinant > 0.0;
        }
    }

    /// <summary>
    /// 인식 서버가 보낸 카메라 기준 위치를 FR5 베이스 좌표로 바꾼다. 계산 기준은 ros/vision/handeye.py 와 같다.
    /// 영상을 찍을 때의 TCP 자세 하나에 대응하므로, 자세가 바뀌면 새로 만든다.
    /// </summary>
    public class CameraToBaseConverter
    {
        const double MmPerMeter = 1000.0;

        readonly RotationMatrix m_CameraToTcp;
        readonly Vector3Mm m_CameraInTcp;
        readonly Vector3Mm m_TcpPosition;
        readonly RotationMatrix m_TcpToBase;

        /// <param name="cameraToTcp">handeye.json 의 R_tc</param>
        /// <param name="cameraInTcp">handeye.json 의 t_c. TCP 에서 본 카메라 위치</param>
        /// <param name="tcpPosition">영상을 찍을 때의 TCP 위치 (베이스 기준)</param>
        /// <param name="tcpRotation">영상을 찍을 때의 TCP 자세 (베이스 기준)</param>
        public CameraToBaseConverter(RotationMatrix cameraToTcp, Vector3Mm cameraInTcp,
            Vector3Mm tcpPosition, RotationMatrix tcpRotation)
        {
            if (!cameraInTcp.IsFinite) throw new ArgumentException("카메라 위치가 숫자가 아닙니다", nameof(cameraInTcp));
            if (!tcpPosition.IsFinite) throw new ArgumentException("TCP 위치가 숫자가 아닙니다", nameof(tcpPosition));

            m_CameraToTcp = cameraToTcp;
            m_CameraInTcp = cameraInTcp;
            m_TcpPosition = tcpPosition;
            m_TcpToBase = tcpRotation;
        }

        /// <param name="x">relative_position_m 의 x. 카메라 축 오른쪽 [m]</param>
        /// <param name="y">relative_position_m 의 y. 카메라 축 아래 [m]</param>
        /// <param name="z">relative_position_m 의 z. 카메라 축 앞 [m]</param>
        /// <param name="tcpRelative">응답의 tcp_relative. true 면 '물체 − TCP', false 면 카메라 원점 기준</param>
        /// <returns>베이스 기준 위치 [mm]. 입력이 숫자가 아니면 결과도 숫자가 아니다.</returns>
        public Vector3Mm Convert(double x, double y, double z, bool tcpRelative)
        {
            Vector3Mm offset = m_CameraToTcp.Rotate(new Vector3Mm(x * MmPerMeter, y * MmPerMeter, z * MmPerMeter));
            // 카메라 원점에서 잰 값은 카메라가 붙은 위치를 더해야 TCP 기준이 된다.
            if (!tcpRelative) offset += m_CameraInTcp;

            return m_TcpPosition + m_TcpToBase.Rotate(offset);
        }
    }
}
