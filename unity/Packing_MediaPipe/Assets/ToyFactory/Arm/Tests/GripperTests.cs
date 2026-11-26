using System;
using NUnit.Framework;
using UnityEngine;

namespace ToyFactory.Arm.Tests
{
    public class GripperTests
    {
        class FakeFingers : IGripperFingers
        {
            public float Offset = -1f;

            public void SetOffset(float meters) => Offset = meters;
        }

        static GripperMotion Motion(IGripperFingers fingers) => new GripperMotion(fingers, 0.01f, 0.03f, 100f);

        [Test]
        public void Target_IsReachedGradually()
        {
            var fingers = new FakeFingers();
            GripperMotion motion = Motion(fingers);
            motion.SetTarget(0f);

            motion.Tick(0.5f);
            Assert.AreEqual(0.02f, fingers.Offset, 1e-5f);
            motion.Tick(1f);

            Assert.AreEqual(0.01f, fingers.Offset, 1e-5f);
            Assert.AreEqual(0f, motion.Percent);
        }

        [TestCase(150f, 100f)]
        [TestCase(-20f, 0f)]
        [TestCase(float.NaN, 100f)]
        [TestCase(float.PositiveInfinity, 100f)]
        public void Target_OutOfRange_IsClampedOrIgnored(float input, float expected)
        {
            GripperMotion motion = Motion(new FakeFingers());
            motion.SetTarget(input);

            motion.Tick(10f);

            Assert.AreEqual(expected, motion.Percent);
        }

        [Test]
        public void ReversedOffsets_AreRejected()
        {
            Assert.Throws<ArgumentException>(() => new GripperMotion(new FakeFingers(), 0.03f, 0.01f, 100f));
        }

        [Test]
        public void Fingers_MoveOppositeAlongZ_KeepingOtherAxes()
        {
            var left = new GameObject("left").transform;
            var right = new GameObject("right").transform;
            left.localPosition = new Vector3(0f, 0.13f, 0f);

            new TransformGripperFingers(left, right).SetOffset(0.02f);

            Assert.AreEqual(new Vector3(0f, 0.13f, -0.02f), left.localPosition);
            Assert.AreEqual(new Vector3(0f, 0f, 0.02f), right.localPosition);
            UnityEngine.Object.DestroyImmediate(left.gameObject);
            UnityEngine.Object.DestroyImmediate(right.gameObject);
        }

        [Test]
        public void Watchdog_ReportsOnce_AndRearmsOnNewInput()
        {
            var watchdog = new InputWatchdog(1f);
            Assert.IsFalse(watchdog.JustTimedOut(100f));

            watchdog.Received(100f);
            Assert.IsFalse(watchdog.JustTimedOut(100.5f));
            Assert.IsTrue(watchdog.JustTimedOut(101.5f));
            Assert.IsFalse(watchdog.JustTimedOut(102f));

            watchdog.Received(103f);
            Assert.IsTrue(watchdog.JustTimedOut(105f));
        }
    }
}
