using System;
using System.Collections.Generic;
using NUnit.Framework;

namespace ToyFactory.Perception.Tests
{
    public class CardTests
    {
        class FakeCardView : ICardView
        {
            public readonly List<string> Shown = new List<string>();

            public void ShowCard(CardFace face) => Shown.Add(face.ToString());
        }

        static string Response(string cardId, bool stale) =>
            "{\"streams\":{\"detections\":{\"data\":null,\"stale\":true},\"card_order\":{\"stale\":" +
            (stale ? "true" : "false") + ",\"data\":{\"card_id\":\"" + cardId + "\",\"fruits\":[\"grape\"]}}}}";

        [TestCase("card_16_a", 16, "a")]
        [TestCase("card_07_b", 7, "b")]
        public void CardId_IsParsed(string cardId, int number, string side)
        {
            Assert.IsTrue(CardFace.TryParse(cardId, out CardFace face));
            Assert.AreEqual(number, face.Number);
            Assert.AreEqual(side, face.Side);
        }

        [TestCase(null)]
        [TestCase("")]
        [TestCase("mock_card")]
        [TestCase("card_16")]
        [TestCase("card_16_c")]
        [TestCase("card_999999999999_a")]
        public void UnknownCardId_IsRejected(string cardId)
        {
            Assert.IsFalse(CardFace.TryParse(cardId, out _));
        }

        [Test]
        public void FreshCard_IsShown_EvenWithoutFruitDetections()
        {
            var view = new FakeCardView();

            Assert.IsTrue(new CardFeed(view).Accept(Response("card_17_a", false)));
            CollectionAssert.AreEqual(new[] { "card_17_a" }, view.Shown);
        }

        [TestCase("card_17_a", true)]
        [TestCase("mock_card", false)]
        public void StaleOrUnknownCard_IsNotShown(string cardId, bool stale)
        {
            var view = new FakeCardView();

            Assert.IsFalse(new CardFeed(view).Accept(Response(cardId, stale)));
            CollectionAssert.IsEmpty(view.Shown);
        }

        [TestCase("")]
        [TestCase("<html>error</html>")]
        [TestCase("{\"streams\":{\"card_order\":{\"data\":null,\"stale\":true}}}")]
        public void MissingCard_IsNotShown(string json)
        {
            var view = new FakeCardView();

            Assert.IsFalse(new CardFeed(view).Accept(json));
            CollectionAssert.IsEmpty(view.Shown);
        }

        [Test]
        public void MissingView_IsRejected()
        {
            Assert.Throws<ArgumentNullException>(() => new CardFeed(null));
        }
    }
}
