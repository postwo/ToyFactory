using NUnit.Framework;

namespace ToyFactory.Twin.Tests
{
    public class ReplayModeTests
    {
        static ReplayControl Control(string runId = "run-1", bool seeking = false) =>
            new ReplayControl { run_id = runId, seeking = seeking };

        static ReplayModeState State() => new ReplayModeState(5.0, 0.5);

        [Test]
        public void 대시보드가_보내는_JSON_을_읽는다()
        {
            ReplayControl read = ReplayControl.Parse(
                "{\"run_id\":\"run-1\",\"t\":12.5,\"playing\":true,\"seeking\":false}");

            Assert.AreEqual("run-1", read.run_id);
            Assert.AreEqual(12.5f, read.t);
            Assert.IsTrue(read.playing);
            Assert.IsFalse(read.seeking);
        }

        [TestCase(null)]
        [TestCase("")]
        [TestCase("{}")]
        [TestCase("{\"run_id\":")]
        public void 읽을_수_없으면_null(string json)
        {
            Assert.IsNull(ReplayControl.Parse(json));
        }

        [Test]
        public void 실행_이름이_오면_재현에_들어가고_한_번만_알린다()
        {
            ReplayModeState state = State();

            Assert.AreEqual(ReplayChange.Entered, state.Apply(Control(), 0.0));
            Assert.AreEqual(ReplayChange.None, state.Apply(Control("run-2"), 1.0));
            Assert.IsTrue(state.IsReplaying);
        }

        [Test]
        public void 빈_실행_이름이면_실시간으로()
        {
            ReplayModeState state = State();
            state.Apply(Control(), 0.0);

            Assert.AreEqual(ReplayChange.Exited, state.Apply(Control(""), 1.0));
            Assert.IsFalse(state.IsReplaying);
            Assert.IsNull(state.Current);
        }

        [Test]
        public void 실시간에서_끝내기가_와도_바뀐_것이_없다()
        {
            Assert.AreEqual(ReplayChange.None, State().Apply(Control(""), 0.0));
        }

        [Test]
        public void 신호가_끊기면_스스로_실시간으로()
        {
            ReplayModeState state = State();
            state.Apply(Control(), 0.0);

            Assert.AreEqual(ReplayChange.None, state.Expire(5.0));
            Assert.AreEqual(ReplayChange.Exited, state.Expire(5.1));
        }

        [Test]
        public void 시점_이동은_잠깐_동안_유지된다()
        {
            ReplayModeState state = State();
            state.Apply(Control(seeking: true), 0.0);
            state.Apply(Control(), 0.1);

            Assert.IsTrue(state.IsSeeking(0.5));
            Assert.IsFalse(state.IsSeeking(0.6));
        }
    }
}
