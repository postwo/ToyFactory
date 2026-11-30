using System;
using UnityEngine;

namespace ToyFactory.Blocks
{
    /// <summary>
    /// +Y 축 방향 관통 구멍의 입구 높이를 메시에서 잰다.
    /// 입구 둘레(구멍보다 조금 큰 원)의 겉면 높이를 재고, 그 평균을 입구 중심 높이로 본다.
    /// 둘레가 평평하면 겉면 높이 그대로이고, 홈이 파인 블록(키위, 스타프루트)은 둘레의 가운데 높이가 된다.
    /// </summary>
    public static class HoleRim
    {
        public readonly struct Entry
        {
            public readonly float Mean, Min, Max;

            public Entry(float mean, float min, float max)
            {
                Mean = mean;
                Min = min;
                Max = max;
            }
        }

        /// <param name="side">+1 이면 +Y 쪽 입구, -1 이면 -Y 쪽 입구</param>
        public static Entry Measure(Vector3[] vertices, int[] triangles, float radius, int samples, int side)
        {
            float sum = 0f, min = float.MaxValue, max = float.MinValue;
            for (int i = 0; i < samples; i++)
            {
                float angle = 2f * Mathf.PI * i / samples;
                float x = radius * Mathf.Cos(angle), z = radius * Mathf.Sin(angle);
                if (!TryOuterHeight(vertices, triangles, x, z, side, out float y))
                    throw new InvalidOperationException($"구멍 둘레에 겉면이 없습니다 (x {x}, z {z})");
                sum += y;
                min = Mathf.Min(min, y);
                max = Mathf.Max(max, y);
            }
            return new Entry(sum / samples, min, max);
        }

        /// <summary>Y 축에 나란한 직선 (x, z) 이 메시와 만나는 점 중 side 쪽으로 가장 바깥의 Y.</summary>
        public static bool TryOuterHeight(Vector3[] vertices, int[] triangles, float x, float z, int side, out float y)
        {
            bool found = false;
            y = 0f;
            for (int i = 0; i < triangles.Length; i += 3)
            {
                Vector3 a = vertices[triangles[i]], b = vertices[triangles[i + 1]], c = vertices[triangles[i + 2]];
                // 미터 단위의 작은 삼각형이라 double 로 계산해야 0 에 가까운 넓이를 구별할 수 있다.
                double det = (double)(b.z - c.z) * (a.x - c.x) + (double)(c.x - b.x) * (a.z - c.z);
                if (Math.Abs(det) < 1e-14) continue;
                double u = ((double)(b.z - c.z) * (x - c.x) + (double)(c.x - b.x) * (z - c.z)) / det;
                double v = ((double)(c.z - a.z) * (x - c.x) + (double)(a.x - c.x) * (z - c.z)) / det;
                double w = 1.0 - u - v;
                if (u < -1e-6 || v < -1e-6 || w < -1e-6) continue;
                float hit = (float)(u * a.y + v * b.y + w * c.y);
                if (!found || hit * side > y * side) y = hit;
                found = true;
            }
            return found;
        }
    }
}
