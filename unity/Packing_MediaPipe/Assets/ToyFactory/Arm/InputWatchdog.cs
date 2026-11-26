namespace ToyFactory.Arm
{
    /// <summary>값이 들어오다가 끊긴 것을 한 번만 알린다. 한 번도 안 들어온 것은 끊김으로 보지 않는다</summary>
    public class InputWatchdog
    {
        readonly float m_TimeoutSeconds;
        float m_LastTime = -1f;
        bool m_Reported;

        public InputWatchdog(float timeoutSeconds)
        {
            m_TimeoutSeconds = timeoutSeconds;
        }

        public void Received(float now)
        {
            m_LastTime = now;
            m_Reported = false;
        }

        public bool JustTimedOut(float now)
        {
            if (m_LastTime < 0f || m_Reported || now - m_LastTime <= m_TimeoutSeconds) return false;

            m_Reported = true;
            return true;
        }
    }
}
