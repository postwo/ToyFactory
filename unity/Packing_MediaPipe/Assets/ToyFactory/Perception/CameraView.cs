using System;

namespace ToyFactory.Perception
{
    /// <summary>카메라가 볼 수 있는 범위. 기본값은 ros/vision/handeye.json 의 폭 848 내부값이다.</summary>
    [Serializable]
    public class CameraSettings
    {
        public double fx = 604.488;
        public double fy = 603.229;
        public double cx = 428.122;
        public double cy = 254.210;
        public int width = 848;
        public int height = 480;

        /// <summary>화면 가장자리에서 이 픽셀 안쪽은 걸쳐 보일 수 있어 보이는 곳으로 치지 않는다</summary>
        public int marginPx = 80;

        // 인식 서버가 받아들이는 깊이 범위 (glr_camera_server/pipeline.py 의 MIN_RANGE_M, MAX_RANGE_M)
        public double minDepthMm = 150;
        public double maxDepthMm = 1200;
    }

    /// <summary>베이스 좌표의 점이 지금 카메라 화면에 보여야 하는지 판단한다. CameraToBaseConverter 의 반대 방향이다.</summary>
    public class CameraView
    {
        readonly RotationMatrix m_CameraToTcp;
        readonly Vector3Mm m_CameraInTcp;
        readonly CameraSettings m_Settings;

        public CameraView(RotationMatrix cameraToTcp, Vector3Mm cameraInTcp, CameraSettings settings)
        {
            m_CameraToTcp = cameraToTcp;
            m_CameraInTcp = cameraInTcp;
            m_Settings = settings ?? throw new ArgumentNullException(nameof(settings));
        }

        public bool Sees(CapturePose pose, Vector3Mm basePoint)
        {
            Vector3Mm fromTcp = pose.Rotation.RotateInverse(new Vector3Mm(basePoint.X - pose.Position.X,
                basePoint.Y - pose.Position.Y, basePoint.Z - pose.Position.Z));
            Vector3Mm point = m_CameraToTcp.RotateInverse(new Vector3Mm(fromTcp.X - m_CameraInTcp.X,
                fromTcp.Y - m_CameraInTcp.Y, fromTcp.Z - m_CameraInTcp.Z));

            // 부정형으로 비교해 숫자가 아닌 값은 보이지 않는 것으로 본다.
            if (!(point.Z >= m_Settings.minDepthMm && point.Z <= m_Settings.maxDepthMm)) return false;

            double u = m_Settings.fx * point.X / point.Z + m_Settings.cx;
            double v = m_Settings.fy * point.Y / point.Z + m_Settings.cy;
            int margin = m_Settings.marginPx;
            return u >= margin && u <= m_Settings.width - margin && v >= margin && v <= m_Settings.height - margin;
        }
    }
}
