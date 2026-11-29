using System;
using UnityEngine;

namespace ToyFactory.Twin
{
    /// <summary>
    /// 대시보드가 /replay/control 로 보내는 값(JSON). 필드 이름은 약속한 JSON 키와 같아야 한다
    /// (dashboard/src/features/replay/service/replayPorts.ts).
    /// </summary>
    [Serializable]
    public class ReplayControl
    {
        /// <summary>비어 있으면 재현을 끝내고 실시간으로 돌아간다는 뜻</summary>
        public string run_id;

        /// <summary>실행 시작부터의 초</summary>
        public float t;

        public bool playing;

        /// <summary>true 면 따라 움직이지 말고 그 자세로 바로 옮긴다</summary>
        public bool seeking;

        /// <summary>읽을 수 없거나 run_id 키가 없으면 null</summary>
        public static ReplayControl Parse(string json)
        {
            // 키가 없는 JSON 을 "실시간으로 돌아가기"로 읽지 않는다.
            if (string.IsNullOrEmpty(json) || !json.Contains("\"run_id\"")) return null;
            try
            {
                return JsonUtility.FromJson<ReplayControl>(json);
            }
            catch (ArgumentException)
            {
                return null;
            }
        }
    }
}
