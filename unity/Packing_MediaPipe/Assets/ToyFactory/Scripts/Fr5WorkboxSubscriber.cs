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

        [Header("그리퍼를 열 때 내려놓기")]
        [Tooltip("놓았다는 알림은 로봇이 촬영 자세로 돌아간 뒤에 온다. 그리퍼를 연결하면 칸에서 여는 순간 내려놓는다")]
        [SerializeField] Fr5GripperSubscriber m_Gripper;
        [Tooltip("그리퍼가 이 % 이상 열리면 놓은 것으로 본다 (run_kitting.py 의 GRIPPER_OPEN_MIN)")]
        [SerializeField, Range(1f, 100f)] float m_OpenPercent = 90f;
        [Tooltip("든 과일의 바닥이 목표 칸 바닥에서 옆으로 이 거리 [m] 안일 때만 내려놓는다")]
        [SerializeField, Min(0f)] float m_ReleaseSideM = 0.03f;
        [Tooltip("든 과일의 바닥이 목표 칸 바닥에서 위로 이 높이 [m] 안일 때만 내려놓는다")]
        [SerializeField, Min(0f)] float m_ReleaseHeightM = 0.025f;

        [Header("작업박스에서 집기")]
        [Tooltip("집었다는 알림은 로봇이 들어 올린 뒤에 온다. 손가락이 내려오면 과일을 그 사이로 옮기고, 그리퍼가 닫히면 바로 든다. 위의 Gripper 가 있어야 한다")]
        [SerializeField] bool m_GrabOnClose = true;
        [Tooltip("처음 인식한 자리에서 옆으로 이 거리 [m] 안에 손가락이 내려온 과일만 옮긴다")]
        [SerializeField, Min(0f)] float m_AimSideM = 0.05f;
        [Tooltip("파지점이 과일 바닥에서 이 높이 [m] 안으로 내려오면 옮기기 시작한다")]
        [SerializeField, Min(0f)] float m_AimHeightM = 0.08f;
        [Tooltip("과일을 손가락 사이로 옮기는 속도 [m/s]")]
        [SerializeField, Min(0.01f)] float m_AimSpeedMps = 0.3f;
        [Tooltip("파지점이 과일 바닥에서 이 높이 [m] 안일 때 닫히면 집는다")]
        [SerializeField, Min(0f)] float m_GrabHeightM = 0.035f;
        [Tooltip("이 % 이하가 아래 시간 동안 계속되면 빈손으로 본다")]
        [SerializeField, Range(0f, 50f)] float m_EmptyPercent = 3f;
        [SerializeField, Min(0f)] float m_EmptyHoldSec = 3f;

        [Header("키트박스에서 집기 (꼬챙이)")]
        [Tooltip("꼬챙이에 꽂으러 집는 것은 알려 주는 토픽이 없어, 칸의 과일 곁에서 그리퍼가 닫히면 들고 열리면 그 자리에 둔다")]
        [SerializeField] bool m_TakeFromKitBox = true;
        [Tooltip("파지점에서 옆으로 이 거리 [m] 안의 칸 과일만 집는다. LIMO 가 서는 자리의 오차를 담는다")]
        [SerializeField, Min(0f)] float m_TakeSideM = 0.05f;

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

        // 지금 들고 가는 과일과 목표 칸. 집은 뒤 닫힌 것을 본 다음에 열려야 놓은 것이다.
        // NonSerialized 가 없으면 스크립트를 다시 컴파일할 때 에디터가 null 을 빈 객체로 되살려, 늘 운반 중으로 본다.
        [System.NonSerialized] PickedMessage m_Carrying;
        bool m_SawClosed;
        // 그리퍼가 열려 이미 칸에 내려놓은 것. 뒤이어 오는 놓았다는 알림은 다시 놓지 않는다.
        (string Item, int Slot)? m_Released;
        // 키트박스에서 하역해 든 과일의 이름. 꼬챙이에 꽂을 때 로그에 쓴다.
        string m_TakenItem;

        // 그리퍼가 열린 것을 본 뒤의 닫힘만 새로 집는 것으로 친다.
        bool m_ReadyToGrab;
        float? m_EmptySince;

        void Reset() => m_Placer = GetComponent<BlockPlacer>();

        void Start()
        {
            if (m_Placer == null)
            {
                Debug.LogError($"{name}: Block Placer 가 연결되지 않았습니다", this);
                return;
            }

            // 씬 다시 불러오기를 끈 상태에서는 이전 Play 의 운반 상태가 남을 수 있다.
            m_Carrying = null;
            m_SawClosed = false;
            m_Released = null;
            m_ReadyToGrab = false;
            m_EmptySince = null;

            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.Subscribe<StringMsg>(m_WorkboxTopic, OnWorkbox);
            m_Ros.Subscribe<StringMsg>(m_PickedTopic, OnPicked);
            m_Ros.Subscribe<StringMsg>(m_PlacedTopic, OnPlaced);
            m_Subscribed = true;
        }

        void Update()
        {
            if (m_Gripper == null || m_Placer == null || !(m_Gripper.LivePercent is float percent)) return;

            if (m_Carrying == null)
            {
                if (m_GrabOnClose) FollowGrab(percent);
                return;
            }

            if (percent < m_OpenPercent)
            {
                m_SawClosed = true;
                return;
            }

            // 칸에서 먼 곳에서 열렸으면 어디에 떨어졌는지 모르므로 놓았다는 알림을 기다린다.
            if (!m_SawClosed || m_KitBox == null
                || !m_Placer.TryGetHeldBottom(m_Carrying.item, out Vector3 bottom)
                || !m_KitBox.IsAtSlot(m_Carrying.target_slot, bottom, m_ReleaseSideM, m_ReleaseHeightM)) return;

            var released = (m_Carrying.item, m_Carrying.target_slot);
            PutInSlot(m_Carrying.item, m_Carrying.target_slot);
            m_Released = released;
        }

        void FollowGrab(float percent)
        {
            bool open = percent >= m_OpenPercent;
            if (open) m_ReadyToGrab = true;

            if (m_Placer.HoldsTaken)
            {
                if (open)
                {
                    string taken = m_TakenItem ?? "과일";
                    Debug.Log(m_Placer.LeaveTaken()
                        ? $"[ToyFactory] {taken} 을(를) 꼬챙이에 꽂았습니다"
                        : $"[ToyFactory] 그리퍼를 열었지만 꼬챙이 위가 아니라 {taken} 을(를) 그 자리에 둡니다", this);
                    m_TakenItem = null;
                }
                return;
            }

            if (!open && m_ReadyToGrab && TakeFromKitBox(out string unloaded, out int unloadedSlot))
            {
                m_ReadyToGrab = false;
                m_TakenItem = unloaded;
                Debug.Log($"[ToyFactory] 키트박스 {unloadedSlot}번 칸의 {unloaded ?? "과일"} 을(를) 하역했습니다 "
                    + $"(그리퍼 {percent:F0} %)", this);
                return;
            }

            if (m_Placer.HasUnconfirmedGrab)
            {
                if (percent > m_EmptyPercent) m_EmptySince = null;
                else m_EmptySince ??= Time.time;

                // 다시 벌어졌거나 빈손으로 끝까지 닫힌 채면 집지 못한 것이다.
                if (open || Time.time - m_EmptySince > m_EmptyHoldSec)
                {
                    Debug.Log($"[ToyFactory] 집기 알림 없이 그리퍼가 {percent:F0} % 라 과일을 작업박스에 돌려놓습니다", this);
                    m_Placer.ReturnGrab();
                }
                return;
            }

            string before = m_Placer.AimedName;
            m_Placer.Aim(m_AimSideM, m_AimHeightM, m_AimSpeedMps * Time.deltaTime);
            string aimed = m_Placer.AimedName;
            if (aimed != null && aimed != before)
                Debug.Log($"[ToyFactory] {aimed} 을(를) 손가락 사이로 옮깁니다 (그리퍼 {percent:F0} %)", this);

            if (open || !m_ReadyToGrab || !m_Placer.TryGrabAimed(m_GrabHeightM)) return;

            m_ReadyToGrab = false;
            m_EmptySince = null;
            Debug.Log($"[ToyFactory] 작업박스에서 {aimed} 을(를) 집었습니다 (그리퍼 {percent:F0} %)", this);
        }

        bool TakeFromKitBox(out string item, out int slot)
        {
            item = null;
            slot = 0;
            if (!m_TakeFromKitBox || m_Placer.HasUnconfirmedGrab) return false;

            if (m_KitBox == null) m_KitBox = GetComponent<KitBoxPlacer>();
            if (m_KitBox == null || !m_Placer.TryGetGripPoint(out Vector3 grip)
                || !m_KitBox.TryTakeNear(grip, m_TakeSideM, m_GrabHeightM, out GameObject block, out item, out slot))
                return false;

            if (m_Placer.TryTake(block)) return true;

            Debug.LogWarning("[ToyFactory] 이미 다른 과일을 들고 있어 키트박스의 과일을 들 수 없습니다", this);
            Destroy(block);
            return false;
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

            if (m_KitBox == null) m_KitBox = GetComponent<KitBoxPlacer>();
            m_Carrying = message.target_slot > 0 ? message : null;
            m_Released = null;
            m_SawClosed = false;
        }

        void OnPlaced(StringMsg msg)
        {
            if (!PlacedMessage.TryParse(msg.data, out PlacedMessage message))
            {
                Debug.LogWarning($"[ToyFactory] {m_PlacedTopic} 메시지를 읽을 수 없습니다", this);
                return;
            }

            // 다시 놓으면 그 사이 돌아간 손의 방향을 알 수 없어, 내려놓은 방향이 기본 방향으로 바뀐다.
            if (m_Released is var (item, slot) && item == message.item && slot == message.slot)
            {
                m_Released = null;
                return;
            }

            PutInSlot(message.item, message.slot);
        }

        void PutInSlot(string item, int slot)
        {
            m_Carrying = null;
            // 들고 있던 것을 내려놓는다. 집기 알림을 놓쳤으면 작업박스에 남은 것을 치운다.
            Quaternion? turn = m_Placer.TryGetHeldTurn(item, out Quaternion held) ? held : (Quaternion?)null;
            m_Placer.Remove(item);

            if (m_KitBox == null) m_KitBox = GetComponent<KitBoxPlacer>();
            if (m_KitBox == null)
            {
                Debug.LogWarning($"[ToyFactory] {name} 에 Kit Box Placer 가 없어 칸에 놓지 못합니다", this);
                return;
            }

            m_KitBox.Put(item, slot, turn);
            Debug.Log($"[ToyFactory] {item} 을(를) 키트박스 {slot}번 칸에 적재했습니다", this);
        }
    }
}
