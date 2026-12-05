// 카드 인식 노드가 알려 준 카드를 씬에 보여 준다. 발행은 ros/src/glr_card_reader (std_msgs/String, JSON).
using System;
using RosMessageTypes.Std;
using ToyFactory.Perception;
using Unity.Robotics.ROSTCPConnector;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/Card Page Subscriber")]
    public class CardPageSubscriber : MonoBehaviour
    {
        // 필드 이름은 발행하는 JSON 의 키와 같아야 JsonUtility 가 읽는다.
        [Serializable]
        class Page
        {
            public string card_id;
        }

        [SerializeField] CardPlacer m_Cards;
        [SerializeField] string m_Topic = RosTopics.CardPage;

        [Header("확인용")]
        [Tooltip("ROS 없이 확인할 때 보일 카드. Play 중에 컴포넌트 메뉴의 '시험: 카드 보이기' 를 누른다")]
        [SerializeField] string m_TestCardId = "card_16_a";

        ROSConnection m_Ros;

        void Reset() => m_Cards = GetComponent<CardPlacer>();

        void Start()
        {
            if (m_Cards == null)
            {
                Debug.LogError($"{name}: Card Placer 가 연결되지 않았습니다", this);
                return;
            }

            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.Subscribe<StringMsg>(m_Topic, OnPage);
        }

        void OnDestroy()
        {
            if (m_Ros != null) m_Ros.Unsubscribe(m_Topic);
        }

        [ContextMenu("시험: 카드 보이기")]
        void ShowTestCard()
        {
            if (!Application.isPlaying || m_Cards == null)
            {
                Debug.LogWarning("[ToyFactory] Play 중이어야 하고 Card Placer 가 연결돼 있어야 합니다", this);
                return;
            }

            OnPage(new StringMsg(JsonUtility.ToJson(new Page { card_id = m_TestCardId })));
        }

        void OnPage(StringMsg msg)
        {
            Page page = null;
            try
            {
                page = JsonUtility.FromJson<Page>(msg.data);
            }
            catch (ArgumentException)
            {
                // 아래에서 함께 알린다.
            }

            if (page == null || !CardFace.TryParse(page.card_id, out CardFace face))
            {
                Debug.LogWarning($"[ToyFactory] {m_Topic} 메시지를 읽을 수 없습니다: {msg.data}", this);
                return;
            }

            m_Cards.ShowCard(face);
        }
    }
}
