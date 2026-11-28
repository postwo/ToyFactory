using System;
using NUnit.Framework;

namespace ToyFactory.Perception.Tests
{
    public class PerceptionFeedTests
    {
        class FakeView : IPerceptionView
        {
            public int Count;
            public string Last;

            public void Show(string json)
            {
                Count++;
                Last = json;
            }
        }

        static string Response(bool stale, string colorStatus) =>
            "{\"streams\":{\"detections\":{\"stale\":" + (stale ? "true" : "false") + ",\"data\":{" +
            "\"tcp_relative\":true,\"detections\":[{\"class\":\"orange\",\"color_status\":\"" + colorStatus + "\"," +
            "\"relative_position_m\":[0.1,0.02,0.3]}]}}}}";

        [Test]
        public void UsableResponse_IsShownAsReceived()
        {
            var view = new FakeView();
            string json = Response(false, "ok");

            Assert.AreEqual(FeedResult.Shown, new PerceptionFeed(view).Accept(json));
            Assert.AreEqual(1, view.Count);
            Assert.AreEqual(json, view.Last);
        }

        [Test]
        public void StaleResponse_KeepsPreviousBlocks()
        {
            var view = new FakeView();

            Assert.AreEqual(FeedResult.NothingUsable, new PerceptionFeed(view).Accept(Response(true, "ok")));
            Assert.AreEqual(0, view.Count);
        }

        [Test]
        public void FreshEmptyResponse_IsShown_SoRemovedFruitsCanBeCleared()
        {
            var view = new FakeView();
            const string json = "{\"streams\":{\"detections\":{\"stale\":false," +
                                "\"data\":{\"tcp_relative\":true,\"detections\":[]}}}}";

            Assert.AreEqual(FeedResult.Shown, new PerceptionFeed(view).Accept(json));
            Assert.AreEqual(1, view.Count);
        }

        [Test]
        public void NoDataYet_IsNotShown()
        {
            var view = new FakeView();
            const string json = "{\"streams\":{\"detections\":{\"data\":null,\"stale\":true}}}";

            Assert.AreEqual(FeedResult.NothingUsable, new PerceptionFeed(view).Accept(json));
            Assert.AreEqual(0, view.Count);
        }

        [TestCase("")]
        [TestCase("<html>error</html>")]
        public void BrokenResponse_IsInvalid(string json)
        {
            var view = new FakeView();

            Assert.AreEqual(FeedResult.Invalid, new PerceptionFeed(view).Accept(json));
            Assert.AreEqual(0, view.Count);
        }

        [Test]
        public void MissingView_IsRejected()
        {
            Assert.Throws<ArgumentNullException>(() => new PerceptionFeed(null));
        }
    }
}
