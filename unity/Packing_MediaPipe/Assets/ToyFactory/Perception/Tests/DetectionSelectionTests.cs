using System.Linq;
using NUnit.Framework;

namespace ToyFactory.Perception.Tests
{
    public class DetectionSelectionTests
    {
        static Detection Fruit(string name, double confidence, string colorStatus = "ok") => new Detection
        {
            @class = name,
            confidence = confidence,
            color_status = colorStatus,
            relative_position_m = new[] { 0.1, 0.0, 0.3 },
        };

        static PerceptionResponse Response(params Detection[] detections) => new PerceptionResponse
        {
            streams = new PerceptionResponse.Streams
            {
                detections = new PerceptionResponse.DetectionStream
                {
                    data = new PerceptionResponse.DetectionData { detections = detections },
                },
            },
        };

        [Test]
        public void SameClassTwice_KeepsMostConfident()
        {
            Detection high = Fruit("grape", 0.9);

            var best = Response(Fruit("grape", 0.6), high, Fruit("grape", 0.7)).BestPerClass();

            Assert.AreSame(high, best.Single());
        }

        [Test]
        public void DifferentClasses_AreAllKept()
        {
            var best = Response(Fruit("grape", 0.6), Fruit("lemon", 0.9)).BestPerClass();

            CollectionAssert.AreEquivalent(new[] { "grape", "lemon" }, best.Select(d => d.@class));
        }

        [Test]
        public void UncertainDetection_DoesNotWin()
        {
            Detection sure = Fruit("grape", 0.5);

            var best = Response(Fruit("grape", 0.99, "uncertain"), sure).BestPerClass();

            Assert.AreSame(sure, best.Single());
        }
    }
}
