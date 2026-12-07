using NUnit.Framework;
using UnityEngine;

namespace ToyFactory.Factory.Tests
{
    public class HaulBodyTests
    {
        GameObject m_Robot;
        GameObject m_Point;
        GameObject m_Box;

        [SetUp]
        public void SetUp()
        {
            m_Robot = new GameObject("robot");
            m_Point = new GameObject("point");
            m_Box = new GameObject("box");
        }

        [TearDown]
        public void TearDown()
        {
            Object.DestroyImmediate(m_Robot);
            Object.DestroyImmediate(m_Point);
            Object.DestroyImmediate(m_Box);
        }

        [Test]
        public void Cargo_FollowsAttachPoint_OnlyWhileCarried()
        {
            var cargo = new FollowingCargo(m_Box.transform, m_Point.transform, m_Robot.transform);
            cargo.Grab();
            m_Point.transform.position = new Vector3(1f, 2f, 3f);
            cargo.Follow();
            Assert.AreEqual(new Vector3(1f, 2f, 3f), m_Box.transform.position);

            cargo.PlaceAt(new Vector3(4f, 0f, 0f), 90f);
            m_Point.transform.position = Vector3.zero;
            cargo.Follow();

            Assert.AreEqual(new Vector3(4f, 0f, 0f), m_Box.transform.position);
        }

        [Test]
        public void Robot_TurnsOffClipEvents()
        {
            Animator animator = m_Robot.AddComponent<Animator>();

            _ = new AnimatedHaulRobot(m_Robot.transform, animator, 0f);

            Assert.IsFalse(animator.fireEvents);
        }

        [Test]
        public void Robot_MovesByStep_AndReportsArrival()
        {
            var robot = new AnimatedHaulRobot(m_Robot.transform, null, 0f);
            var target = new Vector3(0f, 0f, 1f);

            Assert.IsFalse(robot.MoveTowards(target, 0.4f));
            Assert.AreEqual(0.4f, robot.Position.z, 0.001f);
            Assert.IsTrue(robot.MoveTowards(target, 1f));
        }

        [Test]
        public void Robot_TurnsByStep_AndReportsCompletion()
        {
            var robot = new AnimatedHaulRobot(m_Robot.transform, null, 0f);

            Assert.IsFalse(robot.TurnTowards(90f, 30f));
            Assert.AreEqual(30f, m_Robot.transform.localEulerAngles.y, 0.1f);
            Assert.IsTrue(robot.TurnTowards(90f, 90f));
        }
    }
}
