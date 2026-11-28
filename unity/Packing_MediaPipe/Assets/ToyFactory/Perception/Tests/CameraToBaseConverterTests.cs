using System;
using NUnit.Framework;

namespace ToyFactory.Perception.Tests
{
    public class CameraToBaseConverterTests
    {
        // 가짜 데이터의 위치는 소수점 6자리 m 로 반올림돼 있어 0.001 mm 안팎의 오차가 난다.
        const double ToleranceMm = 0.01;

        // FakeData/perception_expected.json 의 hand_eye
        static readonly RotationMatrix CameraToTcp = RotationMatrix.FromRows(
            -0.990013403792993, -0.1345231191392972, -0.04215436783119891,
            0.057071874780572254, -0.6558839971922161, 0.7527011248405259,
            -0.12890407836544243, 0.7427783738398666, 0.657011435164229);
        static readonly Vector3Mm CameraInTcp =
            new Vector3Mm(-0.2882649747620256, -69.29379940470605, -66.8195434465226);

        // FakeData/perception_expected.json 의 tcp_pose (scan_top)
        static CameraToBaseConverter ScanTop() => new CameraToBaseConverter(CameraToTcp, CameraInTcp,
            new Vector3Mm(-708.155, -2.332, 283.85), RotationMatrix.FromFixedXyzDegrees(-147.43, -7.769, 77.354));

        static void AssertPosition(double x, double y, double z, Vector3Mm actual)
        {
            Assert.AreEqual(x, actual.X, ToleranceMm, "x");
            Assert.AreEqual(y, actual.Y, ToleranceMm, "y");
            Assert.AreEqual(z, actual.Z, ToleranceMm, "z");
        }

        // 왼쪽 3개는 perception_latest.json, 오른쪽 3개는 perception_expected.json
        [TestCase(0.090131, 0.04162, 0.307952, -666.7, -79.6, -27.6, TestName = "FakeData_Strawberry")]
        [TestCase(0.010998, 0.052395, 0.315247, -666.7, 0.4, -33.2, TestName = "FakeData_Blueberry")]
        [TestCase(-0.068186, 0.06291, 0.321682, -666.7, 80.4, -37.9, TestName = "FakeData_Orange")]
        [TestCase(0.040169, -0.048831, 0.338325, -566.7, -39.6, -27.7, TestName = "FakeData_Lemon")]
        [TestCase(-0.049082, -0.037863, 0.342709, -566.7, 50.4, -30.0, TestName = "FakeData_Kiwi")]
        public void FakeData_ConvertsToExpectedBasePosition(double x, double y, double z,
            double baseX, double baseY, double baseZ)
        {
            AssertPosition(baseX, baseY, baseZ, ScanTop().Convert(x, y, z, true));
        }

        [Test]
        public void CameraOriginInput_MatchesTcpRelativeInput()
        {
            // 카메라 축으로 본 TCP 위치 = -R_tcᵀ · t_c [mm]. 카메라 서버가 빼는 값이다.
            double tcpX = -(-0.990013403792993 * CameraInTcp.X + 0.057071874780572254 * CameraInTcp.Y
                - 0.12890407836544243 * CameraInTcp.Z);
            double tcpY = -(-0.1345231191392972 * CameraInTcp.X - 0.6558839971922161 * CameraInTcp.Y
                + 0.7427783738398666 * CameraInTcp.Z);
            double tcpZ = -(-0.04215436783119891 * CameraInTcp.X + 0.7527011248405259 * CameraInTcp.Y
                + 0.657011435164229 * CameraInTcp.Z);

            Vector3Mm actual = ScanTop().Convert(0.090131 + tcpX / 1000.0, 0.04162 + tcpY / 1000.0,
                0.307952 + tcpZ / 1000.0, false);

            AssertPosition(-666.7, -79.6, -27.6, actual);
        }

        [Test]
        public void ZeroOffset_IsTcpPosition()
        {
            AssertPosition(-708.155, -2.332, 283.85, ScanTop().Convert(0.0, 0.0, 0.0, true));
        }

        [TestCase(90.0, 0.0, 0.0, 0.0, 0.0, 1.0)]
        [TestCase(0.0, 0.0, 90.0, -1.0, 0.0, 0.0)]
        [TestCase(90.0, 0.0, 90.0, 0.0, 0.0, 1.0)]
        public void FixedXyz_RotatesYAxisInOrder(double rx, double ry, double rz, double x, double y, double z)
        {
            Vector3Mm actual = RotationMatrix.FromFixedXyzDegrees(rx, ry, rz).Rotate(new Vector3Mm(0.0, 1.0, 0.0));

            AssertPosition(x, y, z, actual);
        }

        // 앞 500, 왼쪽 100, 위 200 [mm] → Unity 는 오른쪽이 +x, 위가 +y, 앞이 +z [m]
        [Test]
        public void ToUnityLocal_SwapsAxesAndScalesToMeters()
        {
            var actual = new Vector3Mm(500.0, 100.0, 200.0).ToUnityLocal();

            Assert.AreEqual(-0.1f, actual.x, 1e-6f, "x");
            Assert.AreEqual(0.2f, actual.y, 1e-6f, "y");
            Assert.AreEqual(0.5f, actual.z, 1e-6f, "z");
        }

        static PerceptionResponse Response(bool stale, params Detection[] detections) => new PerceptionResponse
        {
            streams = new PerceptionResponse.Streams
            {
                detections = new PerceptionResponse.DetectionStream
                {
                    stale = stale,
                    data = new PerceptionResponse.DetectionData { tcp_relative = true, detections = detections },
                },
            },
        };

        static Detection Block(string name, string status, params double[] position) =>
            new Detection { @class = name, color_status = status, relative_position_m = position };

        [Test]
        public void Usable_SkipsUncertainAndBrokenDetections()
        {
            var usable = Response(false, Block("orange", "ok", 0.1, 0.2, 0.3),
                Block("kiwi", "uncertain", 0.1, 0.2, 0.3), Block("lemon", "ok", 0.1)).Usable();

            Assert.AreEqual(1, usable.Count);
            Assert.AreEqual("orange", usable[0].@class);
        }

        [Test]
        public void Usable_IsEmptyWhenStaleOrMissing()
        {
            Assert.IsEmpty(Response(true, Block("orange", "ok", 0.1, 0.2, 0.3)).Usable());
            Assert.IsEmpty(new PerceptionResponse().Usable());
        }

        // JsonUtility 는 Unity 안에서만 실행된다.
        [Test, Category("UnityOnly")]
        public void FakeJson_IsReadByJsonUtility()
        {
            string json = System.IO.File.ReadAllText("Assets/ToyFactory/Perception/FakeData/perception_latest.json");

            PerceptionResponse response = UnityEngine.JsonUtility.FromJson<PerceptionResponse>(json);

            Assert.IsTrue(response.streams.detections.data.tcp_relative);
            Assert.AreEqual(5, response.streams.detections.data.detections.Length);
            Assert.AreEqual(4, response.Usable().Count);
            Assert.AreEqual("strawberry", response.Usable()[0].@class);
            Assert.AreEqual(0.307952, response.Usable()[0].relative_position_m[2], 1e-9);
        }

        [Test]
        public void FromRows_RejectsWrongValues()
        {
            Assert.Throws<ArgumentException>(() => RotationMatrix.FromRows(1, 0, 0, 0, 1, 0));
            Assert.Throws<ArgumentException>(() => RotationMatrix.FromRows(2, 0, 0, 0, 1, 0, 0, 0, 1));
            Assert.Throws<ArgumentException>(() => RotationMatrix.FromRows(1, 0, 0, 0, 1, 0, 0, 0, -1));
            Assert.Throws<ArgumentException>(() => RotationMatrix.FromRows(double.NaN, 0, 0, 0, 1, 0, 0, 0, 1));
        }

        [Test]
        public void Converter_RejectsBrokenPose()
        {
            Assert.Throws<ArgumentException>(() => new CameraToBaseConverter(CameraToTcp, CameraInTcp,
                new Vector3Mm(double.NaN, 0.0, 0.0), RotationMatrix.FromFixedXyzDegrees(0.0, 0.0, 0.0)));
        }
    }
}
