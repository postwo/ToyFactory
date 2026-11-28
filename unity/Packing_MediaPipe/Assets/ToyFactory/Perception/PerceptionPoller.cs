// 메인 서버의 GET /perception/latest 를 주기적으로 불러 BlockPlacer 에 넘긴다.
using System.Collections;
using UnityEngine;
using UnityEngine.Networking;

namespace ToyFactory.Perception
{
    [AddComponentMenu("ToyFactory/Perception Poller")]
    public class PerceptionPoller : MonoBehaviour
    {
        [Header("연결")]
        [SerializeField] BlockPlacer m_Placer;

        [Tooltip("비우면 카드는 동기화하지 않는다")]
        [SerializeField] CardPlacer m_Cards;

        [Tooltip("메인 서버 주소. 포트는 ros/src/glr_bringup/config/system.yaml 의 main_server.port")]
        [SerializeField] string m_Url = "http://127.0.0.1:8000/perception/latest";

        [Header("주기")]
        [Tooltip("응답을 받은 뒤 다음 요청까지 쉬는 시간(초)")]
        [SerializeField, Min(0.1f)] float m_IntervalSec = 1f;

        [Tooltip("이 시간(초) 안에 응답이 없으면 실패로 본다")]
        [SerializeField, Min(1)] int m_TimeoutSec = 2;

        PerceptionFeed m_Feed;
        CardFeed m_CardFeed;
        Coroutine m_Loop;
        UnityWebRequest m_Request;
        string m_LastStatus;

        void Reset() => m_Placer = GetComponent<BlockPlacer>();

        void OnEnable()
        {
            if (m_Placer == null)
            {
                Debug.LogError($"{name}: Block Placer 가 연결되지 않았습니다", this);
                enabled = false;
                return;
            }

            m_Feed = new PerceptionFeed(m_Placer);
            m_CardFeed = m_Cards != null ? new CardFeed(m_Cards) : null;
            m_LastStatus = null;
            m_Loop = StartCoroutine(Poll());
        }

        void OnDisable()
        {
            if (m_Loop != null) StopCoroutine(m_Loop);
            m_Loop = null;
            // 코루틴을 중간에 멈추면 요청이 정리되지 않으므로 여기서 닫는다.
            m_Request?.Dispose();
            m_Request = null;
        }

        IEnumerator Poll()
        {
            while (true)
            {
                m_Request = UnityWebRequest.Get(m_Url);
                m_Request.timeout = m_TimeoutSec;
                yield return m_Request.SendWebRequest();

                if (m_Request.result == UnityWebRequest.Result.Success)
                {
                    string json = m_Request.downloadHandler.text;
                    m_CardFeed?.Accept(json);
                    Report(m_Feed.Accept(json));
                }
                else
                {
                    Report($"서버 요청 실패: {m_Request.error}", true);
                }

                m_Request.Dispose();
                m_Request = null;
                yield return new WaitForSeconds(m_IntervalSec);
            }
        }

        void Report(FeedResult result)
        {
            switch (result)
            {
                case FeedResult.Shown:
                    Report("인식 결과를 받고 있습니다", false);
                    break;
                case FeedResult.NothingUsable:
                    Report("인식 결과가 없거나 오래되어 마지막 블록을 유지합니다", true);
                    break;
                default:
                    Report("서버 응답을 읽을 수 없습니다", true);
                    break;
            }
        }

        // 매 요청마다 찍으면 Console 이 넘치므로 상태가 바뀔 때만 알린다.
        void Report(string status, bool warning)
        {
            if (status == m_LastStatus) return;
            m_LastStatus = status;

            string message = $"[ToyFactory] {status} ({m_Url})";
            if (warning) Debug.LogWarning(message, this);
            else Debug.Log(message, this);
        }
    }
}
