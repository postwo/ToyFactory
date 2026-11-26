using System;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;

namespace ToyFactory.Factory.Tests
{
    public class HaulSequenceTests
    {
        const float k_Step = 0.1f;

        // 몸체와 상자가 받은 요청을 순서대로 기록한다.
        class Recorder : IHaulRobot, ICargo
        {
            public readonly List<string> Log = new List<string>();
            public Vector3 Position { get; private set; }

            public void Teleport(Vector3 position, float yaw) => Position = position;

            public void Play(string state) => Log.Add(state);

            public void KeepPlaying(string state)
            {
            }

            public bool MoveTowards(Vector3 target, float maxDistance)
            {
                Position = Vector3.MoveTowards(Position, target, maxDistance);
                return Position == target;
            }

            public bool TurnTowards(float yaw, float maxDegrees) => true;

            public void Grab() => Log.Add("grab");

            public void PlaceAt(Vector3 position, float yaw) => Log.Add("place " + position.x);
        }

        static HaulPlan Plan() => new HaulPlan
        {
            path = new[] { Vector3.zero, new Vector3(0f, 0f, 0.5f) },
            pickupBoxPosition = new Vector3(1f, 0f, 0f),
            dropBoxPosition = new Vector3(2f, 0f, 0f),
            load = new CargoClip("load", 0.4f, 0.2f),
            unload = new CargoClip("unload", 0.4f, 0.2f),
            pauseSeconds = 0.2f,
        };

        static CargoMotionSettings Motion() => ScriptableObject.CreateInstance<CargoMotionSettings>();

        [Test]
        public void Cycle_PicksUpThenDropsThenStartsAgain()
        {
            var recorder = new Recorder();
            var sequence = new HaulSequence(recorder, recorder, Plan(), Motion());

            for (int i = 0; i < 60; i++) sequence.Tick(k_Step);

            CollectionAssert.IsSubsetOf(new[] { "grab", "place 2" }, recorder.Log);
            Assert.Less(recorder.Log.IndexOf("load"), recorder.Log.IndexOf("grab"));
            Assert.Less(recorder.Log.IndexOf("grab"), recorder.Log.IndexOf("unload"));
            Assert.Less(recorder.Log.IndexOf("unload"), recorder.Log.IndexOf("place 2"));
            Assert.Greater(recorder.Log.LastIndexOf("place 1"), recorder.Log.IndexOf("place 2"));
        }

        [Test]
        public void Box_IsNotGrabbedBeforeHandoverTime()
        {
            var recorder = new Recorder();
            var sequence = new HaulSequence(recorder, recorder, Plan(), Motion());

            // 대기 0.2초와 넘겨주기 0.2초가 지나기 전
            for (int i = 0; i < 3; i++) sequence.Tick(k_Step);

            CollectionAssert.DoesNotContain(recorder.Log, "grab");
        }

        [Test]
        public void Path_WithOnePoint_IsRejected()
        {
            var recorder = new Recorder();
            HaulPlan plan = Plan();
            plan.path = new[] { Vector3.zero };

            Assert.Throws<ArgumentException>(() => new HaulSequence(recorder, recorder, plan, Motion()));
        }
    }
}
