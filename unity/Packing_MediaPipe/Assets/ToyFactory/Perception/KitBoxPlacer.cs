// 로봇이 키팅박스 칸에 넣은 과일을 씬의 키트박스 칸에 보여 준다.
// 칸 위치는 씬의 키트박스를 따른다. 토픽에는 칸 번호만 있고, 박스는 LIMO 에 실려 움직인다.
using System.Collections.Generic;
using UnityEngine;

namespace ToyFactory.Perception
{
    [AddComponentMenu("ToyFactory/Kit Box Placer")]
    public class KitBoxPlacer : MonoBehaviour
    {
        [Tooltip("블록 프리팹 표를 가진 컴포넌트")]
        [SerializeField] BlockPlacer m_Blocks;
        [Tooltip("씬의 KitBox. 자식에 칸 위치(Slot_01 …)가 있어야 한다")]
        [SerializeField] Transform m_KitBox;
        [Tooltip("칸 위치 자식의 이름. {0} 자리에 칸 번호가 들어간다")]
        [SerializeField] string m_SlotNameFormat = "Slot_{0:00}";

        readonly Dictionary<int, GameObject> m_Filled = new Dictionary<int, GameObject>();
        // 칸에 놓인 과일의 이름. 꺼낼 때 무엇을 꺼냈는지 로그로 남기는 데 쓴다.
        readonly Dictionary<int, string> m_FilledItems = new Dictionary<int, string>();

        void Reset() => m_Blocks = GetComponent<BlockPlacer>();

        /// <summary>slot 칸에 과일을 놓는다. 1번 칸은 로봇이 빈 박스에서 새로 시작한 것이라 박스를 먼저 비운다.</summary>
        /// <param name="heldTurn">들고 내려온 과일이 기본 방향에서 돌아가 있던 값. 없으면 칸의 방향대로 놓는다</param>
        public void Put(string className, int slot, Quaternion? heldTurn = null)
        {
            if (m_Blocks == null || m_KitBox == null)
            {
                Debug.LogWarning($"{name}: Blocks 와 Kit Box 를 연결해야 합니다", this);
                return;
            }

            Transform point = m_KitBox.Find(string.Format(m_SlotNameFormat, slot));
            if (point == null)
            {
                Debug.LogWarning($"{name}: {m_KitBox.name} 에 {slot}번 칸이 없습니다", this);
                return;
            }

            if (slot == 1)
            {
                // 1번 칸부터 다시 채우는 것은 새 키팅이라, 꼬챙이에 두고 온 지난 과일도 치운다.
                Clear();
                m_Blocks.ClearTaken();
            }
            else Empty(slot);

            // 칸의 자식으로 두면 LIMO 가 움직일 때 함께 간다.
            GameObject block = m_Blocks.CreateDisplayBlock(className, point);
            if (block == null) return;

            if (heldTurn is Quaternion turn) KeepFacing(block.transform, point, turn);
            SitOn(block, point.position);
            m_Filled[slot] = block;
            m_FilledItems[slot] = className;
        }

        /// <summary>point 가 slot 칸 바닥에서 옆으로 maxSide, 위로 maxHeight [m] 안에 있는지.</summary>
        public bool IsAtSlot(int slot, Vector3 point, float maxSide, float maxHeight)
        {
            Transform floor = m_KitBox == null ? null : m_KitBox.Find(string.Format(m_SlotNameFormat, slot));
            if (floor == null) return false;

            Vector3 offset = point - floor.position;
            return offset.y <= maxHeight && new Vector2(offset.x, offset.z).magnitude <= maxSide;
        }

        /// <summary>
        /// slot 칸의 가로 위치가 target 에 오도록 키트박스를 수평으로 옮긴다. LIMO 가 서는 자리는 매번 조금씩 달라
        /// 씬에 놓은 위치만으로는 실물과 맞지 않는다. 칸이 없으면 false.
        /// </summary>
        /// <param name="moved">옮긴 거리 (월드 좌표, 높이는 0)</param>
        public bool TryAlignSlot(int slot, Vector3 target, out Vector3 moved)
        {
            moved = default;
            Transform point = m_KitBox == null ? null : m_KitBox.Find(string.Format(m_SlotNameFormat, slot));
            if (point == null) return false;

            moved = target - point.position;
            moved.y = 0f;
            m_KitBox.position += moved;
            return true;
        }

        /// <summary>
        /// 파지점 grip 에서 옆으로 maxSide, 과일 바닥과의 높이 차이가 maxHeight [m] 안인 칸의 과일 중 가장 가까운 것을
        /// 칸에서 꺼내 준다. 없으면 false.
        /// </summary>
        public bool TryTakeNear(Vector3 grip, float maxSide, float maxHeight, out GameObject block,
            out string item, out int slot)
        {
            block = null;
            item = null;
            slot = 0;
            float nearest = maxSide;
            foreach (KeyValuePair<int, GameObject> entry in m_Filled)
            {
                if (entry.Value == null || !BlockPlacer.TryGetBounds(entry.Value, out Bounds bounds)) continue;

                float side = new Vector2(bounds.center.x - grip.x, bounds.center.z - grip.z).magnitude;
                if (side > nearest || Mathf.Abs(grip.y - bounds.min.y) > maxHeight) continue;

                slot = entry.Key;
                nearest = side;
                block = entry.Value;
            }

            if (block == null) return false;

            m_FilledItems.TryGetValue(slot, out item);
            m_Filled.Remove(slot);
            m_FilledItems.Remove(slot);
            return true;
        }

        [ContextMenu("키팅박스 비우기")]
        public void Clear()
        {
            foreach (int slot in new List<int>(m_Filled.Keys)) Empty(slot);
        }

        void Empty(int slot)
        {
            if (!m_Filled.TryGetValue(slot, out GameObject block)) return;

            Destroy(block);
            m_Filled.Remove(slot);
            m_FilledItems.Remove(slot);
        }

        // 내려놓은 면이 그대로 보이게 들고 있던 방향을 따른다. 칸에 비스듬히 걸치지 않도록 칸 기준 90° 단위로 맞춘다.
        static void KeepFacing(Transform block, Transform slot, Quaternion heldTurn)
        {
            float angle = Vector3.SignedAngle(
                Vector3.ProjectOnPlane(slot.right, Vector3.up),
                Vector3.ProjectOnPlane(heldTurn * Vector3.right, Vector3.up), Vector3.up);
            block.rotation = Quaternion.AngleAxis(90f * Mathf.Round(angle / 90f), Vector3.up) * block.rotation;
        }

        // 프리팹마다 기준점이 달라, 보이는 모양의 바닥 가운데를 칸 바닥 가운데에 맞춘다.
        static void SitOn(GameObject block, Vector3 floor)
        {
            if (!BlockPlacer.TryGetBounds(block, out Bounds bounds)) return;

            block.transform.position += floor - new Vector3(bounds.center.x, bounds.min.y, bounds.center.z);
        }
    }
}
