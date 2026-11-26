// 영상 한 장을 만드는 데 필요한 두 단계. 시험에서는 가짜를 넣는다.
using System;
using Unity.Collections;
using UnityEngine;
using UnityEngine.Experimental.Rendering;
using UnityEngine.Rendering;

namespace ToyFactory.Robot
{
    /// <summary>렌더 텍스처의 픽셀(RGBA32)을 나중에 건네준다</summary>
    public interface IPixelReader
    {
        void Read(RenderTexture source, byte[] destination, Action<bool> completed);
    }

    /// <summary>RGBA32 픽셀을 JPEG 로 바꾼다. 작업 스레드에서 불린다</summary>
    public interface IJpegEncoder
    {
        byte[] Encode(byte[] pixels, int width, int height, int quality);
    }

    public sealed class GpuPixelReader : IPixelReader
    {
        public void Read(RenderTexture source, byte[] destination, Action<bool> completed)
        {
            AsyncGPUReadback.Request(source, 0, TextureFormat.RGBA32, request =>
            {
                if (!request.hasError) request.GetData<byte>().CopyTo(destination);
                completed(!request.hasError);
            });
        }
    }

    public sealed class UnityJpegEncoder : IJpegEncoder
    {
        public byte[] Encode(byte[] pixels, int width, int height, int quality) =>
            ImageConversion.EncodeArrayToJPG(
                pixels, GraphicsFormat.R8G8B8A8_SRGB, (uint)width, (uint)height, 0, quality);
    }
}
