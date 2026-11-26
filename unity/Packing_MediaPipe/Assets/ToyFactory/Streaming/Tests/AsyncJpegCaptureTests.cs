using System;
using System.Text.RegularExpressions;
using System.Threading;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.TestTools;

namespace ToyFactory.Robot.Tests
{
    public class AsyncJpegCaptureTests
    {
        // 읽기를 끝내는 시점을 시험이 정한다.
        class ManualReader : IPixelReader
        {
            public int Reads;
            Action<bool> m_Completed;

            public void Read(RenderTexture source, byte[] destination, Action<bool> completed)
            {
                Reads++;
                m_Completed = completed;
            }

            public void Finish(bool succeeded) => m_Completed(succeeded);
        }

        class FakeEncoder : IJpegEncoder
        {
            public bool Fail;

            public byte[] Encode(byte[] pixels, int width, int height, int quality)
            {
                if (Fail) throw new InvalidOperationException("encode failed");
                return new[] { (byte)width, (byte)height, (byte)quality };
            }
        }

        // 압축은 작업 스레드에서 끝나므로 잠시 기다린다.
        static byte[] WaitFor(AsyncJpegCapture capture)
        {
            byte[] jpeg = null;
            SpinWait.SpinUntil(() => capture.TryTake(out jpeg, out _) || !capture.Busy, 2000);
            return jpeg;
        }

        [Test]
        public void Request_WhileBusy_IsIgnored()
        {
            var reader = new ManualReader();
            var capture = new AsyncJpegCapture(4, 2, 80, reader, new FakeEncoder());

            capture.Request(null);
            capture.Request(null);

            Assert.IsTrue(capture.Busy);
            Assert.AreEqual(1, reader.Reads);
        }

        [Test]
        public void Result_IsTakenOnce_WithRequestTime()
        {
            var reader = new ManualReader();
            var capture = new AsyncJpegCapture(4, 2, 80, reader, new FakeEncoder());
            DateTime before = DateTime.UtcNow;
            capture.Request(null);
            reader.Finish(true);

            byte[] jpeg = null;
            DateTime capturedUtc = default;
            Assert.IsTrue(SpinWait.SpinUntil(() => capture.TryTake(out jpeg, out capturedUtc), 2000));

            CollectionAssert.AreEqual(new byte[] { 4, 2, 80 }, jpeg);
            Assert.That(capturedUtc, Is.InRange(before, DateTime.UtcNow));
            Assert.IsFalse(capture.TryTake(out _, out _));
            Assert.IsFalse(capture.Busy);
        }

        [Test]
        public void ReadFailure_FreesCaptureForNextFrame()
        {
            var reader = new ManualReader();
            var capture = new AsyncJpegCapture(4, 2, 80, reader, new FakeEncoder());
            capture.Request(null);

            reader.Finish(false);

            Assert.IsFalse(capture.Busy);
            Assert.IsFalse(capture.TryTake(out _, out _));
        }

        [Test]
        public void EncodeFailure_IsLogged_AndDoesNotBlock()
        {
            var reader = new ManualReader();
            var capture = new AsyncJpegCapture(4, 2, 80, reader, new FakeEncoder { Fail = true });
            LogAssert.Expect(LogType.Exception, new Regex("encode failed"));
            capture.Request(null);
            reader.Finish(true);

            Assert.IsNull(WaitFor(capture));
            Assert.IsFalse(capture.Busy);
        }

        [Test]
        public void InvalidSize_IsRejected()
        {
            Assert.Throws<ArgumentOutOfRangeException>(
                () => new AsyncJpegCapture(0, 2, 80, new ManualReader(), new FakeEncoder()));
        }

        // 실제 GPU 읽기와 압축: 화면이 뒤집히거나 색이 바뀌면 실패한다.
        [Test]
        public void RealReaderAndEncoder_KeepSizeOrientationAndColor()
        {
            if (!SystemInfo.supportsAsyncGPUReadback) Assert.Ignore("GPU 가 없는 환경");

            var source = new Texture2D(32, 32, TextureFormat.RGBA32, false);
            for (int y = 0; y < 32; y++)
            {
                // Texture2D 는 아래 줄이 y=0 이다. 아래는 빨강, 위는 파랑.
                for (int x = 0; x < 32; x++) source.SetPixel(x, y, y < 16 ? Color.red : Color.blue);
            }

            source.Apply();
            var target = new RenderTexture(32, 32, 0, RenderTextureFormat.ARGB32);
            Graphics.Blit(source, target);
            var capture = new AsyncJpegCapture(32, 32, 95, new GpuPixelReader(), new UnityJpegEncoder());

            capture.Request(target);
            AsyncGPUReadback.WaitAllRequests();
            byte[] jpeg = WaitFor(capture);

            Assert.IsNotNull(jpeg);
            var decoded = new Texture2D(2, 2);
            decoded.LoadImage(jpeg);
            Assert.AreEqual(32, decoded.width);
            Assert.Greater(decoded.GetPixel(16, 4).r, 0.8f);
            Assert.Greater(decoded.GetPixel(16, 28).b, 0.8f);

            RenderTexture.active = null;
            target.Release();
            UnityEngine.Object.DestroyImmediate(target);
            UnityEngine.Object.DestroyImmediate(source);
            UnityEngine.Object.DestroyImmediate(decoded);
        }
    }
}
