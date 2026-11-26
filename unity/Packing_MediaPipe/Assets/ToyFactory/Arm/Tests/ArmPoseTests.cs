using System;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;

namespace ToyFactory.Arm.Tests
{
    public class ArmPoseTests
    {
        class FakeJoint : IArmJoint
        {
            public readonly List<float> Snaps = new List<float>();

            public void Snap(float degrees) => Snaps.Add(degrees);
        }

        [Test]
        public void Apply_GivesEachJointItsAngle_InOrder()
        {
            var first = new FakeJoint();
            var second = new FakeJoint();

            new ArmPoseApplier(new IArmJoint[] { first, second }).Apply(new[] { 10f, -20f });

            CollectionAssert.AreEqual(new[] { 10f }, first.Snaps);
            CollectionAssert.AreEqual(new[] { -20f }, second.Snaps);
        }

        [Test]
        public void Apply_WithWrongCount_ThrowsWithoutMovingAnyJoint()
        {
            var joint = new FakeJoint();
            var applier = new ArmPoseApplier(new IArmJoint[] { joint });

            Assert.Throws<ArgumentException>(() => applier.Apply(new[] { 1f, 2f }));
            Assert.IsEmpty(joint.Snaps);
        }

        [Test]
        public void ArticulationJoint_SetsDriveTarget()
        {
            var root = new GameObject("root");
            root.AddComponent<ArticulationBody>().immovable = true;
            var child = new GameObject("child");
            child.transform.SetParent(root.transform);
            ArticulationBody body = child.AddComponent<ArticulationBody>();
            body.jointType = ArticulationJointType.RevoluteJoint;

            new ArticulationArmJoint(body).Snap(35f);

            Assert.AreEqual(35f, body.xDrive.target, 0.001f);
            UnityEngine.Object.DestroyImmediate(root);
        }
    }
}
