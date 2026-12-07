// 대시보드가 보내는 시점 명령을 받아 전체 보기 카메라를 움직인다.
//
// geometry_msgs/Twist 를 속도가 아니라 '씬에 놓인 초기 시점에서의 오프셋'으로 쓴다.
// 보내는 쪽은 dashboard/src/features/live/camera/OrbitView.ts 의 toTwist.
//   angular.z = 좌우 회전(도), angular.y = 위아래 회전(도)
//   linear.x  = 확대 단계,     linear.y  = 오른쪽 이동(m), linear.z = 위 이동(m)
// 모두 0 이면 초기 시점이다. 절댓값이라 메시지가 빠져도 어긋나지 않는다.
using RosMessageTypes.Geometry;
using Unity.Robotics.ROSTCPConnector;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/Overview Camera Controller")]
    [RequireComponent(typeof(Camera))]
    public class OverviewCameraController : MonoBehaviour
    {
        [Header("ROS")]
        [SerializeField] string m_Topic = RosTopics.OverviewCameraCommand;

        [Header("회전 중심")]
        [Tooltip("초기 위치에서 정면으로 이 거리(m)에 있는 점을 중심으로 돈다")]
        [SerializeField] float m_PivotDistance = 2.66f;

        [Header("범위")]
        [SerializeField] OrbitLimits m_Limits = new OrbitLimits
        {
            minPitchDeg = 5f,
            maxPitchDeg = 85f,
            maxZoom = 1.5f,
            maxPanM = 2f,
        };

        OrbitCameraRig m_Rig;
        ROSConnection m_Ros;

        void Start()
        {
            m_Rig = new OrbitCameraRig(transform.position, transform.rotation, m_PivotDistance, m_Limits);
            m_Ros = ROSConnection.GetOrCreateInstance();
            m_Ros.Subscribe<TwistMsg>(m_Topic, OnCommand);
        }

        void OnDestroy()
        {
            if (m_Ros != null) m_Ros.Unsubscribe(m_Topic);
        }

        void OnCommand(TwistMsg msg)
        {
            m_Rig.Solve((float)msg.angular.z, (float)msg.angular.y,
                        (float)msg.linear.x, (float)msg.linear.y, (float)msg.linear.z,
                        out Vector3 position, out Quaternion rotation);
            transform.SetPositionAndRotation(position, rotation);
        }
    }
}
