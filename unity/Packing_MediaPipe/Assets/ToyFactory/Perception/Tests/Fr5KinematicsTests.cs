using System;
using NUnit.Framework;

namespace ToyFactory.Perception.Tests
{
    public class Fr5KinematicsTests
    {
        static readonly Fr5Kinematics Tool2 = new Fr5Kinematics(new Vector3Mm(-0.68, -2.932, 162.487));

        // ros/manipulator/taught_poses.csv 에 컨트롤러가 기록한 값: j1~j6, x, y, z, rx, ry, rz
        [TestCase(new[] { 150.486f, -67.168f, 109.056f, -142.593f, -89.703f, -35.726f },
            new[] { 582.785, -208.542, 41.377 }, new[] { -171.106, -5.988, -84.227 }, TestName = "card")]
        [TestCase(new[] { -3.998f, -75.820f, 92.905f, -138.753f, -101.161f, 3.201f },
            new[] { -708.155, -2.332, 283.850 }, new[] { -147.430, -7.769, 77.354 }, TestName = "scan_top")]
        [TestCase(new[] { 163.062f, -56.241f, 49.942f, -98.374f, -80.492f, 4.868f },
            new[] { 803.847, -92.413, 324.898 }, new[] { -165.946, 10.411, -109.292 }, TestName = "scan_workbox")]
        [TestCase(new[] { -0.974f, -123.862f, -50.275f, -79.197f, 95.169f, 20.362f },
            new[] { 803.847, -92.413, 324.898 }, new[] { -165.946, 10.411, -109.292 }, TestName = "scan_workbox_r")]
        public void TaughtPose_MatchesController(float[] joints, double[] xyz, double[] rpy)
        {
            CapturePose pose = Tool2.Solve(joints);

            Assert.AreEqual(xyz[0], pose.Position.X, 0.5);
            Assert.AreEqual(xyz[1], pose.Position.Y, 0.5);
            Assert.AreEqual(xyz[2], pose.Position.Z, 0.5);

            RotationMatrix expected = RotationMatrix.FromFixedXyzDegrees(rpy[0], rpy[1], rpy[2]);
            foreach (var axis in new[] { new Vector3Mm(1, 0, 0), new Vector3Mm(0, 1, 0), new Vector3Mm(0, 0, 1) })
            {
                Vector3Mm want = expected.Rotate(axis), got = pose.Rotation.Rotate(axis);
                Assert.AreEqual(want.X, got.X, 1e-3);
                Assert.AreEqual(want.Y, got.Y, 1e-3);
                Assert.AreEqual(want.Z, got.Z, 1e-3);
            }
        }

        [Test]
        public void WrongJointCount_IsRejected()
        {
            Assert.Throws<ArgumentException>(() => Tool2.Solve(new float[5]));
        }

        [Test]
        public void BrokenJointValue_IsRejected()
        {
            Assert.Throws<ArgumentException>(() => Tool2.Solve(new[] { 0f, float.NaN, 0f, 0f, 0f, 0f }));
        }
    }
}
