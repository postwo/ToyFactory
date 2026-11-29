using System.Globalization;
using System.Threading;
using NUnit.Framework;

namespace ToyFactory.Twin.Tests
{
    public class TwinMetricsTests
    {
        [Test]
        public void SlidingMax_는_창을_벗어난_값을_버린다()
        {
            var max = new SlidingMax(2.0);
            max.Add(0.0, 9f);
            max.Add(1.5, 3f);

            Assert.AreEqual(9f, max.Read(2.0));
            Assert.AreEqual(3f, max.Read(2.5));
            Assert.IsNull(max.Read(10.0));
        }

        [Test]
        public void 절대_지연은_최근_최댓값()
        {
            var meter = new LatencyMeter(LatencyMode.Absolute, 2.0, 60.0);
            meter.Add(0.0, 40f);
            meter.Add(0.5, 60f);

            Assert.AreEqual(60f, meter.Read(1.0));
        }

        [Test]
        public void 흔들림은_시계_차이를_빼고_늘어난_만큼()
        {
            var meter = new LatencyMeter(LatencyMode.Jitter, 2.0, 60.0);
            meter.Add(0.0, -5000f);
            meter.Add(5.0, -4880f);

            Assert.AreEqual(120f, meter.Read(5.0).Value, 0.001f);
        }

        [Test]
        public void 지연_값이_끊기면_null()
        {
            var meter = new LatencyMeter(LatencyMode.Jitter, 2.0, 60.0);
            meter.Add(0.0, 10f);

            Assert.IsNull(meter.Read(3.0));
        }

        [Test]
        public void 오차는_이전_목표와_실제의_차이()
        {
            var meter = new JointErrorMeter(2, 2.0, 0.05f);
            meter.Add(0.0, new[] { 10f, 20f }, new[] { 9f, 22.5f }, new[] { 12f, 20f });

            Assert.AreEqual(1f, meter.Joint(0.0, 0).Value, 0.001f);
            Assert.AreEqual(2.5f, meter.Joint(0.0, 1).Value, 0.001f);
            Assert.AreEqual(2.5f, meter.MovingMax(0.0).Value, 0.001f);
        }

        [Test]
        public void 목표가_그대로면_이동_중_최댓값은_없다()
        {
            var meter = new JointErrorMeter(1, 2.0, 0.05f);
            meter.Add(0.0, new[] { 10f }, new[] { 9f }, new[] { 10.01f });

            Assert.IsNotNull(meter.Joint(0.0, 0));
            Assert.IsNull(meter.MovingMax(0.0));
        }

        [Test]
        public void 모르는_관절은_건너뛴다()
        {
            var meter = new JointErrorMeter(2, 2.0, 0.05f);
            meter.Add(0.0, new[] { float.NaN, 0f }, new[] { 0f, 1f }, new[] { 5f, 0f });

            Assert.IsNull(meter.Joint(0.0, 0));
            Assert.AreEqual(1f, meter.Joint(0.0, 1));
            Assert.IsNull(meter.MovingMax(0.0));
        }

        [Test]
        public void JSON_은_모르는_값을_null_로_쓴다()
        {
            var metrics = new TwinMetrics { JointErrorsDeg = new float?[] { 1.5f, null } };

            Assert.AreEqual(
                "{\"latency_ms_max_2s\":null,\"latency_mode\":\"jitter\",\"joint_err_moving_max_deg\":null,"
                + "\"joint_err_deg\":[1.5,null],\"input_age_s\":{\"fr5_joint\":null,\"gripper\":null,\"limo\":null}}",
                TwinMetricsJson.Write(metrics));
        }

        [Test]
        public void JSON_의_소수점은_언어_설정과_무관하게_점()
        {
            CultureInfo before = Thread.CurrentThread.CurrentCulture;
            try
            {
                Thread.CurrentThread.CurrentCulture = new CultureInfo("de-DE");
                var metrics = new TwinMetrics { LatencyMs = 60.5f, LatencyMode = LatencyMode.Absolute };

                StringAssert.StartsWith(
                    "{\"latency_ms_max_2s\":60.5,\"latency_mode\":\"absolute\"", TwinMetricsJson.Write(metrics));
            }
            finally
            {
                Thread.CurrentThread.CurrentCulture = before;
            }
        }
    }
}
