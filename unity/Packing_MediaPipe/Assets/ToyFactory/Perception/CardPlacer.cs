// 인식한 카드를 이 오브젝트 자리에 놓는다. 실물 카드는 늘 같은 자리에 두므로 위치와 놓인 방향은 맞추지 않는다.
using System;
using System.Collections.Generic;
using UnityEngine;
#if UNITY_EDITOR
using UnityEditor;
#endif

namespace ToyFactory.Perception
{
    [AddComponentMenu("ToyFactory/Card Placer")]
    public class CardPlacer : MonoBehaviour, ICardView
    {
        [Serializable]
        class CardPrefab
        {
            public int number;
            public GameObject prefab;

            public CardPrefab(int number, GameObject prefab)
            {
                this.number = number;
                this.prefab = prefab;
            }
        }

        [SerializeField] CardPrefab[] m_Cards;

        [Tooltip("프리팹을 돌리지 않았을 때 위에서 보이는 면")]
        [SerializeField] string m_UpSide = "b";

        readonly HashSet<int> m_Unknown = new HashSet<int>();
        GameObject m_Card;
        GameObject m_Prefab;

        public void ShowCard(CardFace face)
        {
            GameObject prefab = PrefabFor(face.Number);
            if (prefab == null)
            {
                // 이전 카드를 남기면 실물과 다른 카드가 보이므로 지운다.
                if (m_Card != null) Destroy(m_Card);
                m_Card = null;

                // 요청마다 불리므로 카드마다 한 번만 알린다.
                if (m_Unknown.Add(face.Number))
                    Debug.LogWarning($"[ToyFactory] {face} 에 연결된 카드 프리팹이 없습니다", this);
                return;
            }

            if (m_Card == null || m_Prefab != prefab)
            {
                if (m_Card != null) Destroy(m_Card);
                m_Card = Instantiate(prefab, transform);
                m_Card.transform.localPosition = Vector3.zero;
                // 보여 주기만 하는 카드다. 물리가 켜져 있으면 놓은 자리에서 밀리거나 로봇과 부딪힌다.
                foreach (Rigidbody body in m_Card.GetComponentsInChildren<Rigidbody>()) body.isKinematic = true;
                foreach (Collider part in m_Card.GetComponentsInChildren<Collider>()) part.enabled = false;
                m_Prefab = prefab;
            }

            // 카드의 세로 방향(z)을 축으로 뒤집어야 그림의 위아래가 유지된다.
            Quaternion flip = face.Side == m_UpSide ? Quaternion.identity : Quaternion.AngleAxis(180f, Vector3.forward);
            m_Card.transform.localRotation = flip * prefab.transform.localRotation;
        }

        GameObject PrefabFor(int number)
        {
            if (m_Cards == null) return null;

            foreach (CardPrefab card in m_Cards)
                if (card.number == number) return card.prefab;
            return null;
        }

#if UNITY_EDITOR
        // 컴포넌트를 처음 붙일 때 실물에서 쓰는 카드를 채워 둔다. Inspector 에서 바꿀 수 있다.
        void Reset()
        {
            int[] numbers = { 16, 17, 18 };
            m_Cards = Array.ConvertAll(numbers, number => new CardPrefab(number,
                AssetDatabase.LoadAssetAtPath<GameObject>($"Assets/ToyFactory/Prefabs/Cards/Prefab/Card_{number}.prefab")));
        }
#endif
    }
}
