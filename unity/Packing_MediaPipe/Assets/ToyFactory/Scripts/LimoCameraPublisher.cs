// LIMO 앞 카메라를 압축 영상 토픽으로 발행한다 (계획안 7장 '장면 구성').
// 640x480 · 15 fps 부터 시작하고, 라인 검출·ArUco·YOLO 노드가 이 토픽을 받는다.
//
// 카메라에 targetTexture 를 걸어 두면 Unity 가 매 프레임 알아서 그려 넣는다.
// URP 에서 Camera.Render() 를 직접 부르면 경고가 남으므로 부르지 않고, 발행 주기마다
// 이미 그려진 결과만 읽어 간다.
using RosMessageTypes.Sensor;
using RosMessageTypes.Std;
using Unity.Robotics.ROSTCPConnector;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/LIMO Camera Publisher")]
    [RequireComponent(typeof(Camera))]
    public class LimoCameraPublisher : MonoBehaviour
    {
        [Header("ROS")]
        [SerializeField] string m_Topic = RosTopics.LimoCameraCompressed;
        [SerializeField] string m_FrameId = RosTopics.LimoCameraFrame;

        [Header("영상")]
        [SerializeField] int m_Width = 640;
        [SerializeField] int m_Height = 480;

        [Tooltip("발행 주기(fps). 0 이면 발행하지 않는다")]
        [SerializeField] float m_Fps = 15f;

        [Range(1, 100)]
        [SerializeField] int m_JpegQuality = 70;

        ROSConnection m_Ros;
        Camera m_Camera;
        RenderTexture m_PreviousCameraTarget;
        RenderTexture m_Target;
        Texture2D m_Readback;
        float m_NextPublishTime;

        /// <summary>지금까지 발행한 프레임 수. 연결 확인용</summary>
        public int PublishedFrames { get; private set; }

        void Start()
        {
            m_Camera = GetComponent<Camera>();
            m_Target = new RenderTexture(m_Width, m_Height, 24, RenderTextureFormat.ARGB32);
            m_Target.name = "LimoCameraTarget";
            m_Readback = new Texture2D(m_Width, m_Height, TextureFormat.RGB24, false);
            m_PreviousCameraTarget = m_Camera.targetTexture;
            m_Camera.targetTexture = m_Target;

            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.RegisterPublisher<CompressedImageMsg>(m_Topic);
        }

        void OnDestroy()
        {
            if (m_Camera != null && m_Target != null && m_Camera.targetTexture == m_Target)
            {
                m_Camera.targetTexture = m_PreviousCameraTarget;
            }
            if (m_Target != null)
            {
                m_Target.Release();
                Destroy(m_Target);
            }
            if (m_Readback != null)
            {
                Destroy(m_Readback);
            }
        }

        void Update()
        {
            if (m_Fps <= 0f || Time.time < m_NextPublishTime) return;
            m_NextPublishTime = Time.time + 1f / m_Fps;
            PublishFrame();
        }

        void PublishFrame()
        {
            if (m_Ros == null || m_Target == null || !m_Target.IsCreated() || m_Readback == null) return;

            RenderTexture previous = RenderTexture.active;
            try
            {
                RenderTexture.active = m_Target;
                m_Readback.ReadPixels(new Rect(0f, 0f, m_Width, m_Height), 0, 0);
                m_Readback.Apply(false);
            }
            finally
            {
                RenderTexture.active = previous;
            }

            var msg = new CompressedImageMsg();
            StampNow(msg.header);
            msg.header.frame_id = m_FrameId;
            msg.format = "jpeg";
            msg.data = m_Readback.EncodeToJPG(m_JpegQuality);

            m_Ros.Publish(m_Topic, msg);
            PublishedFrames++;
        }

        // HeaderMsg 의 stamp 는 ROS1 과 ROS2 에서 형이 다르다(sec 이 uint / int).
        // Robotics → ROS Settings 에서 고른 쪽에 맞춰 컴파일되도록 분기해 둔다.
        static void StampNow(HeaderMsg header)
        {
            System.TimeSpan sinceEpoch = System.DateTime.UtcNow - new System.DateTime(
                1970, 1, 1, 0, 0, 0, System.DateTimeKind.Utc);
            double seconds = sinceEpoch.TotalSeconds;
            double whole = System.Math.Floor(seconds);

#if ROS2
            header.stamp.sec = (int)whole;
#else
            header.stamp.sec = (uint)whole;
#endif
            header.stamp.nanosec = (uint)((seconds - whole) * 1e9);
        }
    }
}
