using System;
using NUnit.Framework;

namespace ToyFactory.Perception.Tests
{
    public class RemovedFruitTests
    {
        static readonly RotationMatrix CameraToTcp = RotationMatrix.FromRows(
            -0.9855078131566664, -0.1424739821618031, -0.09231503456448675,
            0.021152468102510487, -0.6427359386666163, 0.7658102131073927,
            -0.16843825637541426, 0.7527557389374433, 0.636439128301648);

        static readonly Vector3Mm CameraInTcp = new Vector3Mm(4.7226, -74.883, -53.2938);

        static readonly CapturePose Pose = new CapturePose(new Vector3Mm(803.847, -92.413, 324.898),
            RotationMatrix.FromFixedXyzDegrees(-165.946, 10.411, -109.292));

        static CameraView View() => new CameraView(CameraToTcp, CameraInTcp, new CameraSettings());

        /// <summary>화면의 (u, v) 픽셀, 깊이 depthMm 에 있는 점의 베이스 좌표</summary>
        static Vector3Mm PointAt(double u, double v, double depthMm)
        {
            var k = new CameraSettings();
            double x = (u - k.cx) / k.fx * depthMm / 1000.0, y = (v - k.cy) / k.fy * depthMm / 1000.0;
            return new CameraToBaseConverter(CameraToTcp, CameraInTcp, Pose.Position, Pose.Rotation)
                .Convert(x, y, depthMm / 1000.0, false);
        }

        [TestCase(424, 240, 400, true, TestName = "center")]
        [TestCase(120, 120, 400, true, TestName = "inside_margin")]
        [TestCase(20, 240, 400, false, TestName = "left_edge")]
        [TestCase(424, 470, 400, false, TestName = "bottom_edge")]
        [TestCase(1200, 240, 400, false, TestName = "outside")]
        [TestCase(424, 240, 100, false, TestName = "too_close")]
        [TestCase(424, 240, 2000, false, TestName = "too_far")]
        [TestCase(424, 240, -400, false, TestName = "behind_camera")]
        public void Visibility_MatchesProjectedPixel(double u, double v, double depthMm, bool expected)
        {
            Assert.AreEqual(expected, View().Sees(Pose, PointAt(u, v, depthMm)));
        }

        [Test]
        public void BrokenPoint_IsNotSeen()
        {
            Assert.IsFalse(View().Sees(Pose, new Vector3Mm(double.NaN, 0, 0)));
        }

        [Test]
        public void Removed_OnlyAfterConsecutiveMisses()
        {
            var tracker = new AbsenceTracker(3);

            Assert.IsFalse(tracker.Observe("grape", false, true));
            Assert.IsFalse(tracker.Observe("grape", false, true));
            Assert.IsTrue(tracker.Observe("grape", false, true));
            Assert.IsFalse(tracker.Observe("grape", false, true));
        }

        [TestCase(true, true)]
        [TestCase(false, false)]
        public void SeenOrOutOfView_ResetsCount(bool seen, bool expected)
        {
            var tracker = new AbsenceTracker(2);
            tracker.Observe("grape", false, true);

            tracker.Observe("grape", seen, expected);

            Assert.IsFalse(tracker.Observe("grape", false, true));
        }

        [Test]
        public void Fruits_AreCountedSeparately()
        {
            var tracker = new AbsenceTracker(2);
            tracker.Observe("grape", false, true);

            Assert.IsFalse(tracker.Observe("lemon", false, true));
            Assert.IsTrue(tracker.Observe("grape", false, true));
        }

        [Test]
        public void InvalidLimit_IsRejected()
        {
            Assert.Throws<ArgumentOutOfRangeException>(() => new AbsenceTracker(0));
        }
    }
}
