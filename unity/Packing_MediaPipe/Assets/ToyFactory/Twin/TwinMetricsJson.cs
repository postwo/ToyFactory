using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace ToyFactory.Twin
{
    /// <summary>/twin/metrics 한 번에 보내는 값. 모르는 값은 null</summary>
    public struct TwinMetrics
    {
        public float? LatencyMs;
        public LatencyMode LatencyMode;
        public float? JointErrorMovingMaxDeg;
        public IReadOnlyList<float?> JointErrorsDeg;
        public float? JointInputAgeSec;
        public float? GripperInputAgeSec;
        public float? LimoInputAgeSec;
    }

    /// <summary>
    /// 대시보드와 약속한 JSON(dashboard/src/features/process/domain/twin.ts)을 만든다.
    /// JsonUtility 는 null 을 쓰지 못해 직접 만든다. 모르는 값을 0 으로 보내면 정상처럼 보인다.
    /// </summary>
    public static class TwinMetricsJson
    {
        public static string Write(TwinMetrics metrics)
        {
            var json = new StringBuilder("{");
            json.Append("\"latency_ms_max_2s\":").Append(Number(metrics.LatencyMs));
            json.Append(",\"latency_mode\":\"")
                .Append(metrics.LatencyMode == LatencyMode.Absolute ? "absolute" : "jitter").Append('"');
            json.Append(",\"joint_err_moving_max_deg\":").Append(Number(metrics.JointErrorMovingMaxDeg));
            json.Append(",\"joint_err_deg\":[");
            int count = metrics.JointErrorsDeg?.Count ?? 0;
            for (int i = 0; i < count; i++)
            {
                if (i > 0) json.Append(',');
                json.Append(Number(metrics.JointErrorsDeg[i]));
            }
            json.Append("],\"input_age_s\":{\"fr5_joint\":").Append(Number(metrics.JointInputAgeSec));
            json.Append(",\"gripper\":").Append(Number(metrics.GripperInputAgeSec));
            json.Append(",\"limo\":").Append(Number(metrics.LimoInputAgeSec));
            return json.Append("}}").ToString();
        }

        static string Number(float? value)
        {
            if (value == null || float.IsNaN(value.Value) || float.IsInfinity(value.Value)) return "null";
            // PC 의 언어 설정에 따라 소수점이 쉼표가 되면 JSON 이 깨진다.
            return value.Value.ToString("0.###", CultureInfo.InvariantCulture);
        }
    }
}
