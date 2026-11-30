// 작업박스 인식 결과를 받아 블록을 놓고, 로봇이 집은 블록은 그리퍼에 붙이고, 칸에 넣은 블록은 키팅박스에 놓는다.
//
// 발행은 ros/vision/kitting/publish_workbox.py 와 run_kitting.py 가 한다 (std_msgs/String, JSON).
using RosMessageTypes.Std;
using ToyFactory.Perception;
using Unity.Robotics.ROSTCPConnector;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/FR5 Workbox Subscriber")]
    public class Fr5WorkboxSubscriber : MonoBehaviour
    {
        [SerializeField] BlockPlacer m_Placer;
        [Tooltip("비우면 같은 오브젝트에서 찾는다")]
        [SerializeField] KitBoxPlacer m_KitBox;

        [Header("ROS")]
        [SerializeField] string m_WorkboxTopic = RosTopics.WorkboxItems;
        [SerializeField] string m_PickedTopic = RosTopics.KittingPicked;
        [SerializeField] string m_PlacedTopic = RosTopics.KittingPlaced;

        [Header("확인용")]
        [Tooltip("ROS 없이 확인할 때 넣을 인식 결과. Play 중에 컴포넌트 메뉴의 '시험 파일 넣기' 를 누른다")]
        [SerializeField] TextAsset m_TestJson;
        [Tooltip("'시험: 키팅박스 채우기' 에서 1번 칸부터 차례로 넣을 과일")]
        [SerializeField] string[] m_TestKitting = { "blueberry", "strawberry", "orange", "grape", "starfruit" };

        [Tooltip("'시험: 과일 집기' 에서 집을 과일")]
        [SerializeField] string m_TestPick = "grape";

        ROSConnection m_Ros;
        bool m_Subscribed;

        void Reset() => m_Placer = GetComponent<BlockPlacer>();

        void Start()
        {
            if (m_Placer == null)
            {
                Debug.LogError($"{name}: Block Placer 가 연결되지 않았습니다", this);
                return;
            }

            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.Subscribe<StringMsg>(m_WorkboxTopic, OnWorkbox);
            m_Ros.Subscribe<StringMsg>(m_PickedTopic, OnPicked);
            m_Ros.Subscribe<StringMsg>(m_PlacedTopic, OnPlaced);
            m_Subscribed = true;
        }

        void OnDestroy()
        {
            if (!m_Subscribed || m_Ros == null) return;

            m_Ros.Unsubscribe(m_WorkboxTopic);
            m_Ros.Unsubscribe(m_PickedTopic);
            m_Ros.Unsubscribe(m_PlacedTopic);
            m_Subscribed = false;
        }

        [ContextMenu("시험 파일 넣기")]
        void ShowTestJson()
        {
            if (!Application.isPlaying || m_Placer == null || m_TestJson == null)
            {
                Debug.LogWarning("[ToyFactory] Play 중이어야 하고 Block Placer 와 Test Json 이 연결돼 있어야 합니다", this);
                return;
            }

            OnWorkbox(new StringMsg(m_TestJson.text));
        }

        [ContextMenu("시험: 과일 집기")]
        void PickTestFruit()
        {
            if (!Application.isPlaying || m_Placer == null)
            {
                Debug.LogWarning("[ToyFactory] Play 중이어야 하고 Block Placer 가 연결돼 있어야 합니다", this);
                return;
            }

            OnPicked(new StringMsg(JsonUtility.ToJson(new PickedMessage { @event = "picked", item = m_TestPick })));
        }

        [ContextMenu("시험: 키팅박스 채우기")]
        void FillTestKitting()
        {
            if (!Application.isPlaying || m_Placer == null)
            {
                Debug.LogWarning("[ToyFactory] Play 중이어야 하고 Block Placer 가 연결돼 있어야 합니다", this);
                return;
            }

            // 실제 메시지와 같은 길을 지나가게 JSON 으로 만들어 넣는다.
            for (int i = 0; i < m_TestKitting.Length; i++)
                OnPlaced(new StringMsg(JsonUtility.ToJson(
                    new PlacedMessage { @event = "placed", item = m_TestKitting[i], slot = i + 1 })));
        }

        void OnWorkbox(StringMsg msg)
        {
            if (!WorkboxMessage.TryParse(msg.data, out WorkboxMessage message))
            {
                Debug.LogWarning($"[ToyFactory] {m_WorkboxTopic} 메시지를 읽을 수 없습니다", this);
                return;
            }

            m_Placer.ShowWorkbox(message.Placeable());
        }

        void OnPicked(StringMsg msg)
        {
            if (!PickedMessage.TryParse(msg.data, out PickedMessage message))
            {
                Debug.LogWarning($"[ToyFactory] {m_PickedTopic} 메시지를 읽을 수 없습니다", this);
                return;
            }

            m_Placer.PickUp(message.item);
        }

        void OnPlaced(StringMsg msg)
        {
            if (!PlacedMessage.TryParse(msg.data, out PlacedMessage message))
            {
                Debug.LogWarning($"[ToyFactory] {m_PlacedTopic} 메시지를 읽을 수 없습니다", this);
                return;
            }

            // 들고 있던 것을 내려놓는다. 집기 알림을 놓쳤으면 작업박스에 남은 것을 치운다.
            m_Placer.Remove(message.item);

            if (m_KitBox == null) m_KitBox = GetComponent<KitBoxPlacer>();
            if (m_KitBox == null)
            {
                Debug.LogWarning($"[ToyFactory] {name} 에 Kit Box Placer 가 없어 칸에 놓지 못합니다", this);
                return;
            }

            m_KitBox.Put(message.item, message.slot);
        }
    }
}
