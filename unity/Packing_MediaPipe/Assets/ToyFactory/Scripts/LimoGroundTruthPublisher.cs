// LIMO 의 실제 위치와 방향을 /sim/ground_truth (geometry_msgs/PoseStamped) 로 발행한다.
//
// 받는 쪽은 둘이다. 평가 스크립트(evaluate.py)와 대시보드 평면도(rosbridge 경유).
// 로봇 쪽 노드는 이 값을 쓰지 않는다. 쓰면 실물에는 없는 정답을 보고 움직이게 된다.
//
// 좌표 변환은 ROS-TCP-Connector 의 To<FLU>() 에 맡긴다. ROS 는 x 앞 · y 왼쪽 · z 위(오른손),
// Unity 는 z 앞 · x 오른쪽 · y 위(왼손)이다. 값은 씬의 월드 좌표 그대로이므로 작업장 원점이
// 대시보드 평면도의 어디에 놓이는지는 대시보드 .env 의 VITE_UNITY_ORIGIN_* 로 맞춘다.
using RosMessageTypes.Geometry;
using Unity.Robotics.ROSTCPConnector;
using Unity.Robotics.ROSTCPConnector.ROSGeometry;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/LIMO Ground Truth Publisher")]
    public class LimoGroundTruthPublisher : MonoBehaviour
    {
        [Header("ROS")]
        [SerializeField] string m_Topic = RosTopics.GroundTruth;
        [SerializeField] string m_FrameId = RosTopics.WorldFrame;

        [Header("대상")]
        [Tooltip("위치를 읽을 오브젝트. 비워 두면 이 컴포넌트가 붙은 오브젝트")]
        [SerializeField] Transform m_Target;

        [Header("주기")]
        [Tooltip("발행 주기(Hz). 0 이면 발행하지 않는다. /cmd_vel 과 같은 20 이 기본")]
        [SerializeField] float m_PublishHz = 20f;

        ROSConnection m_Ros;
        PublishThrottle m_Throttle;

        /// <summary>지금까지 발행한 메시지 수. 연결 확인용</summary>
        public int PublishedCount { get; private set; }

        void Start()
        {
            if (m_Target == null) m_Target = transform;
            m_Throttle = new PublishThrottle(m_PublishHz);
            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.RegisterPublisher<PoseStampedMsg>(m_Topic);
        }

        void Update()
        {
            if (m_Ros == null || !m_Throttle.TryAcquire(Time.time)) return;
            m_Ros.Publish(m_Topic, BuildMessage());
            PublishedCount++;
        }

        PoseStampedMsg BuildMessage()
        {
            var msg = new PoseStampedMsg();
            RosStamp.Now(msg.header);
            msg.header.frame_id = m_FrameId;
            msg.pose.position = m_Target.position.To<FLU>();
            msg.pose.orientation = m_Target.rotation.To<FLU>();
            return msg;
        }
    }
}
