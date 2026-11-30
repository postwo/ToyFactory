using UnityEngine;

namespace ToyFactory.Blocks
{
    /// <summary>
    /// 블록의 구멍 정답 점 두 개. A 는 블록을 세웠을 때 위(+Y), B 는 아래(-Y) 입구다.
    /// 관통 구멍이라 겉모습만으로 A·B 를 구별할 수 없는 블록이 있다.
    /// </summary>
    public class HoleEntries : MonoBehaviour
    {
        public const string EntryAName = "HoleEntry_A";
        public const string EntryBName = "HoleEntry_B";

        [SerializeField] Transform m_EntryA;
        [SerializeField] Transform m_EntryB;
        [Tooltip("Scene 화면에 두 점과 선을 그린다")]
        [SerializeField] bool m_DrawGizmo = true;
        [SerializeField, Min(0f)] float m_PointRadius = 0.0012f;
        [Tooltip("방향이 보이도록 양 끝 밖으로 선을 더 긋는 길이 [m]")]
        [SerializeField, Min(0f)] float m_Extension = 0.012f;

        public Transform EntryA => m_EntryA;
        public Transform EntryB => m_EntryB;

        public void Bind(Transform entryA, Transform entryB)
        {
            m_EntryA = entryA;
            m_EntryB = entryB;
        }

#if UNITY_EDITOR
        void OnDrawGizmos()
        {
            if (!m_DrawGizmo || m_EntryA == null || m_EntryB == null) return;
            Vector3 a = m_EntryA.position, b = m_EntryB.position;
            Vector3 along = (a - b).normalized * m_Extension;

            // 선은 구멍 속을 지나므로 가려지지 않게 항상 위에 그린다.
            var previous = UnityEditor.Handles.zTest;
            UnityEditor.Handles.zTest = UnityEngine.Rendering.CompareFunction.Always;
            UnityEditor.Handles.color = Color.magenta;
            UnityEditor.Handles.DrawAAPolyLine(3f, a, b);
            UnityEditor.Handles.DrawDottedLine(a, a + along, 2f);
            UnityEditor.Handles.DrawDottedLine(b, b - along, 2f);
            UnityEditor.Handles.color = Color.red;
            UnityEditor.Handles.SphereHandleCap(0, a, Quaternion.identity, 2f * m_PointRadius, EventType.Repaint);
            UnityEditor.Handles.color = Color.blue;
            UnityEditor.Handles.SphereHandleCap(0, b, Quaternion.identity, 2f * m_PointRadius, EventType.Repaint);
            UnityEditor.Handles.zTest = previous;
        }
#endif
    }
}
