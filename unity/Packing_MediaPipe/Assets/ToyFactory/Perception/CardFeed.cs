using System;
using UnityEngine;

namespace ToyFactory.Perception
{
    /// <summary>인식한 카드를 화면에 보여 주는 쪽</summary>
    public interface ICardView
    {
        void ShowCard(CardFace face);
    }

    /// <summary>GET /perception/latest 응답에서 카드 인식 결과만 꺼내 전달한다. 과일 인식의 상태와는 무관하다.</summary>
    public class CardFeed
    {
        // 필드 이름은 서버 JSON 의 키와 같아야 JsonUtility 가 읽는다.
        [Serializable]
        class Response
        {
            public Streams streams;
        }

        [Serializable]
        class Streams
        {
            public CardStream card_order;
        }

        [Serializable]
        class CardStream
        {
            public CardData data;
            public bool stale;
        }

        [Serializable]
        class CardData
        {
            public string card_id;
        }

        readonly ICardView m_View;

        public CardFeed(ICardView view)
        {
            m_View = view ?? throw new ArgumentNullException(nameof(view));
        }

        /// <returns>카드를 전달했으면 true</returns>
        public bool Accept(string json)
        {
            Response response;
            try
            {
                response = JsonUtility.FromJson<Response>(json);
            }
            catch (ArgumentException)
            {
                return false;
            }

            // 오래된 결과를 넘기면 Play 를 시작할 때 지난번 카드가 나타난다.
            CardStream card = response?.streams?.card_order;
            if (card == null || card.stale || !CardFace.TryParse(card.data?.card_id, out CardFace face)) return false;

            m_View.ShowCard(face);
            return true;
        }
    }
}
