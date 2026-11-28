using System;
using NUnit.Framework;

namespace ToyFactory.Perception.Tests
{
    public class StillnessDetectorTests
    {
        static StillnessDetector Detector() => new StillnessDetector(0.1f, 1f, 0.5f);

        static float[] Joints(float first) => new[] { first, -67f, 109f, -142f, -89f, -35f };

        /// <summary>start 부터 end 까지 0.25초 간격으로 같은 값을 넣는다</summary>
        static void Hold(StillnessDetector detector, float[] joints, float start, float end)
        {
            for (float t = start; t <= end; t += 0.25f) detector.Observe(joints, t);
        }

        [Test]
        public void NoData_IsNotStill()
        {
            Assert.IsFalse(Detector().IsStill(10f));
        }

        [Test]
        public void SameJoints_AreStillAfterSettleTime()
        {
            StillnessDetector detector = Detector();

            Hold(detector, Joints(10f), 0f, 0.75f);
            Assert.IsFalse(detector.IsStill(0.75f));
            detector.Observe(Joints(10.05f), 1f);

            Assert.IsTrue(detector.IsStill(1f));
        }

        [Test]
        public void Movement_RestartsSettleTime()
        {
            StillnessDetector detector = Detector();
            Hold(detector, Joints(10f), 0f, 2f);

            detector.Observe(Joints(12f), 2.25f);
            Assert.IsFalse(detector.IsStill(2.25f));
            Hold(detector, Joints(12f), 2.5f, 3.25f);

            Assert.IsTrue(detector.IsStill(3.25f));
        }

        [Test]
        public void SlowCreep_IsNotStill()
        {
            StillnessDetector detector = Detector();

            // 한 번에 0.06도씩이라 직전 값과만 비교하면 멈춘 것처럼 보인다.
            for (int i = 0; i <= 20; i++)
            {
                detector.Observe(Joints(10f + 0.06f * i), 0.25f * i);
                Assert.IsFalse(detector.IsStill(0.25f * i));
            }
        }

        [Test]
        public void ReusedArray_StillDetectsMovement()
        {
            StillnessDetector detector = Detector();
            float[] shared = Joints(10f);
            Hold(detector, shared, 0f, 2f);

            shared[0] = 20f;
            detector.Observe(shared, 2.25f);

            Assert.IsFalse(detector.IsStill(2.25f));
        }

        [Test]
        public void MissingData_IsNotStill()
        {
            StillnessDetector detector = Detector();
            Hold(detector, Joints(10f), 0f, 2f);

            Assert.IsFalse(detector.IsStill(3f));
            detector.Observe(Joints(10f), 5f);
            Assert.IsFalse(detector.IsStill(5f));
        }

        [Test]
        public void BrokenValue_IsNotStill()
        {
            StillnessDetector detector = Detector();

            Hold(detector, Joints(float.NaN), 0f, 2f);

            Assert.IsFalse(detector.IsStill(2f));
        }

        [Test]
        public void InvalidSettings_AreRejected()
        {
            Assert.Throws<ArgumentOutOfRangeException>(() => new StillnessDetector(-1f, 1f, 1f));
            Assert.Throws<ArgumentOutOfRangeException>(() => new StillnessDetector(0.1f, 1f, 0f));
        }
    }
}
