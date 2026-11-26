using NUnit.Framework;

namespace ToyFactory.Robot.Tests
{
    public class PublishThrottleTests
    {
        [Test]
        public void FirstCall_IsAllowed()
        {
            Assert.IsTrue(new PublishThrottle(10f).TryAcquire(0f));
        }

        [Test]
        public void CallWithinInterval_IsRejected_ThenAllowedAfterIt()
        {
            var throttle = new PublishThrottle(10f);
            throttle.TryAcquire(1f);

            Assert.IsFalse(throttle.TryAcquire(1.05f));
            Assert.IsTrue(throttle.TryAcquire(1.11f));
        }

        [TestCase(0f)]
        [TestCase(-5f)]
        public void NonPositiveRate_NeverAllows(float hz)
        {
            Assert.IsFalse(new PublishThrottle(hz).TryAcquire(100f));
        }
    }
}
