using System;
using UnityEngine;

namespace ToyFactory.Perception
{
    /// <summary>인식 응답 JSON 을 받아 화면에 놓는 쪽</summary>
    public interface IPerceptionView
    {
        void Show(string json);
    }

    public enum FeedResult
    {
        /// <summary>화면에 전달했다</summary>
        Shown,
        /// <summary>쓸 수 있는 인식 결과가 없다 (오래됨, 아직 없음)</summary>
        NothingUsable,
        /// <summary>응답을 읽을 수 없다</summary>
        Invalid,
    }

    /// <summary>서버 응답 중 최신인 것만 화면에 전달한다.</summary>
    public class PerceptionFeed
    {
        readonly IPerceptionView m_View;

        public PerceptionFeed(IPerceptionView view)
        {
            m_View = view ?? throw new ArgumentNullException(nameof(view));
        }

        // 최신인 빈 결과는 과일을 모두 치운 것일 수 있어 넘긴다. 끊기거나 오래된 결과는 근거가 되지 않는다.
        public FeedResult Accept(string json)
        {
            PerceptionResponse response;
            try
            {
                response = JsonUtility.FromJson<PerceptionResponse>(json);
            }
            catch (ArgumentException)
            {
                return FeedResult.Invalid;
            }

            if (response?.streams == null) return FeedResult.Invalid;
            if (!response.IsFresh) return FeedResult.NothingUsable;

            m_View.Show(json);
            return FeedResult.Shown;
        }
    }
}
