// 꼬챙이 위에서 놓은 과일이 막대를 따라 손잡이(또는 먼저 꽂힌 과일) 위까지 떨어지게 한다.
// 보여 주기용 과일에는 물리가 없고, 가는 막대에 구멍을 끼우는 것은 충돌 계산으로 맞추기 어려워 직접 내린다.
using UnityEngine;

namespace ToyFactory.Perception
{
    public class SkewerFall : MonoBehaviour
    {
        // 꼬챙이 프리팹의 자식 이름. RodBase 는 손잡이 윗면이다.
        const string k_RodBase = "RodBase";

        float m_TargetY;
        float m_TopY;
        float m_Speed;

        /// <summary>
        /// fruit 의 가운데가 어느 꼬챙이에서 옆으로 maxSide [m] 안이고 손잡이보다 위면, 막대 축에 맞추고 떨어뜨린다.
        /// 그런 꼬챙이가 없으면 아무것도 하지 않고 false.
        /// </summary>
        public static bool TryDrop(GameObject fruit, float maxSide)
        {
            if (!BlockPlacer.TryGetBounds(fruit, out Bounds bounds)) return false;

            Transform rod = null;
            float nearest = maxSide;
            foreach (Transform part in FindObjectsByType<Transform>())
            {
                if (part.name != k_RodBase) continue;

                float side = new Vector2(bounds.center.x - part.position.x, bounds.center.z - part.position.z).magnitude;
                if (side > nearest || bounds.max.y < part.position.y) continue;

                rod = part;
                nearest = side;
            }

            if (rod == null) return false;

            // 같은 막대에 먼저 꽂힌 과일이 있으면 그 위에 쌓는다.
            float floor = rod.position.y;
            foreach (SkewerFall below in rod.parent.GetComponentsInChildren<SkewerFall>())
                floor = Mathf.Max(floor, below.m_TopY);

            fruit.transform.position += new Vector3(rod.position.x - bounds.center.x, 0f, rod.position.z - bounds.center.z);
            fruit.transform.SetParent(rod.parent, true);

            SkewerFall fall = fruit.AddComponent<SkewerFall>();
            fall.m_TargetY = fruit.transform.position.y + Mathf.Min(0f, floor - bounds.min.y);
            fall.m_TopY = floor + bounds.size.y;
            return true;
        }

        void Update()
        {
            m_Speed += -Physics.gravity.y * Time.deltaTime;
            Vector3 position = transform.position;
            position.y = Mathf.Max(m_TargetY, position.y - m_Speed * Time.deltaTime);
            transform.position = position;
            if (position.y <= m_TargetY) enabled = false;
        }
    }
}
