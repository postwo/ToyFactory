using System.Linq;
using NUnit.Framework;

namespace ToyFactory.Perception.Tests
{
    public class WorkboxMessageTests
    {
        const string Sample =
            "{\"stamp\": 1234.5, \"pose\": \"scan_workbox_r\", \"frame\": \"fr5_base_mm\", \"count\": 1," +
            "\"correction\": {\"tilt_deg\": 0.8, \"dz_mm\": -19.5, \"offset_model\": \"2026-11-30\"}," +
            "\"items\": [{\"id\": 0, \"fruit\": \"grape\", \"status\": \"ok\", \"x\": 557.3, \"y\": 0.8, \"z\": 40.0," +
            "\"height_mm\": 25.0, \"hole_visible\": true, \"x_scan\": 554.7, \"y_scan\": -1.2," +
            "\"px\": [960, 540], \"color_dist\": 3.0}]}";

        static WorkboxItem Item(string fruit, string status, double x = 600) =>
            new WorkboxItem { fruit = fruit, status = status, x = x };

        [Test]
        public void Sample_ReadsCorrectedPosition()
        {
            Assert.IsTrue(WorkboxMessage.TryParse(Sample, out WorkboxMessage message));

            WorkboxItem item = message.Placeable().Single();
            Assert.AreEqual("grape", item.fruit);
            Assert.AreEqual(557.3, item.x, 1e-6);
            Assert.AreEqual(0.8, item.y, 1e-6);
            Assert.AreEqual(40.0, item.z, 1e-6);
        }

        [TestCase("")]
        [TestCase("not json")]
        [TestCase("{\"frame\": \"camera\", \"items\": []}")]
        public void UnreadableOrOtherFrame_IsRejected(string json)
        {
            Assert.IsFalse(WorkboxMessage.TryParse(json, out _));
        }

        [Test]
        public void UnknownFruit_IsNotPlaceable()
        {
            var message = new WorkboxMessage { items = new[] { Item("", "uncertain"), Item("lemon", "unsure") } };

            Assert.AreEqual("lemon", message.Placeable().Single().fruit);
        }

        [Test]
        public void SameFruitTwice_KeepsTheSureOne()
        {
            WorkboxItem sure = Item("grape", "ok", 700);
            var message = new WorkboxMessage { items = new[] { Item("grape", "unsure"), sure } };

            Assert.AreSame(sure, message.Placeable().Single());
        }

        [Test]
        public void PickedEvent_ReadsItem()
        {
            Assert.IsTrue(PickedMessage.TryParse(
                "{\"event\":\"picked\",\"stamp\":1.0,\"item\":\"grape\",\"target_slot\":1}", out PickedMessage message));
            Assert.AreEqual("grape", message.item);
        }

        [Test]
        public void PlacedEvent_ReadsItemAndSlot()
        {
            Assert.IsTrue(PlacedMessage.TryParse(
                "{\"event\":\"placed\",\"stamp\":1.0,\"item\":\"grape\",\"slot\":3,\"placed_count\":3,\"slot_count\":5}",
                out PlacedMessage message));
            Assert.AreEqual("grape", message.item);
            Assert.AreEqual(3, message.slot);
        }

        [TestCase("{\"event\":\"picked\",\"item\":\"grape\",\"slot\":1}")]
        [TestCase("{\"event\":\"placed\",\"item\":\"grape\"}")]
        [TestCase("{\"event\":\"placed\",\"item\":\"\",\"slot\":1}")]
        public void IncompletePlacedEvent_IsRejected(string json)
        {
            Assert.IsFalse(PlacedMessage.TryParse(json, out _));
        }

        [Test]
        public void PlacedEvent_IsNotPicked()
        {
            Assert.IsFalse(PickedMessage.TryParse("{\"event\":\"placed\",\"item\":\"grape\",\"slot\":1}", out _));
        }
    }
}
