// ROS 메시지 헤더에 현재 시각을 찍는 공용 도우미.
using RosMessageTypes.Std;

namespace ToyFactory.Robot
{
    public static class RosStamp
    {
        static readonly System.DateTime k_Epoch = new System.DateTime(1970, 1, 1, 0, 0, 0, System.DateTimeKind.Utc);

        // HeaderMsg 의 stamp 는 ROS1 과 ROS2 에서 형이 다르다(sec 이 uint / int).
        // Robotics → ROS Settings 에서 고른 쪽에 맞춰 컴파일되도록 분기해 둔다.
        public static void Now(HeaderMsg header)
        {
            double seconds = (System.DateTime.UtcNow - k_Epoch).TotalSeconds;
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
