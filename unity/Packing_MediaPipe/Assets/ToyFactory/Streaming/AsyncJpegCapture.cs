// 렌더 텍스처를 메인 스레드를 멈추지 않고 JPEG 로 바꾼다.
// 픽셀 읽기는 비동기로, 압축은 작업 스레드에서 한다. 한 번에 한 장만 처리한다.
using System;
using System.Threading.Tasks;
using UnityEngine;

namespace ToyFactory.Robot
{
    public sealed class AsyncJpegCapture
    {
        readonly int m_Width;
        readonly int m_Height;
        readonly int m_Quality;
        readonly IPixelReader m_Reader;
        readonly IJpegEncoder m_Encoder;
        readonly byte[] m_Pixels;
        Task<byte[]> m_Encoding;
        DateTime m_CapturedUtc;
        bool m_Reading;

        public AsyncJpegCapture(int width, int height, int quality, IPixelReader reader, IJpegEncoder encoder)
        {
            if (width <= 0) throw new ArgumentOutOfRangeException(nameof(width));
            if (height <= 0) throw new ArgumentOutOfRangeException(nameof(height));

            m_Width = width;
            m_Height = height;
            m_Quality = quality;
            m_Reader = reader ?? throw new ArgumentNullException(nameof(reader));
            m_Encoder = encoder ?? throw new ArgumentNullException(nameof(encoder));
            m_Pixels = new byte[width * height * 4];
        }

        /// <summary>앞 장을 아직 처리 중이면 true. 이때 Request 는 아무것도 하지 않는다</summary>
        public bool Busy => m_Reading || m_Encoding != null;

        public void Request(RenderTexture source)
        {
            if (Busy) return;

            m_Reading = true;
            m_CapturedUtc = DateTime.UtcNow;
            m_Reader.Read(source, m_Pixels, OnRead);
        }

        /// <summary>압축이 끝났으면 한 번만 true 를 돌려준다. capturedUtc 는 읽기를 요청한 시각</summary>
        public bool TryTake(out byte[] jpeg, out DateTime capturedUtc)
        {
            jpeg = null;
            capturedUtc = m_CapturedUtc;
            if (m_Encoding == null || !m_Encoding.IsCompleted) return false;

            Task<byte[]> done = m_Encoding;
            m_Encoding = null;
            if (done.IsFaulted)
            {
                Debug.LogException(done.Exception);
                return false;
            }

            jpeg = done.Result;
            return true;
        }

        void OnRead(bool succeeded)
        {
            m_Reading = false;
            if (!succeeded) return;

            m_Encoding = Task.Run(() => m_Encoder.Encode(m_Pixels, m_Width, m_Height, m_Quality));
        }
    }
}
