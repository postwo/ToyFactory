namespace ToyFactory.Twin
{
    public enum ReplayChange
    {
        None,
        Entered,
        Exited,
    }

    /// <summary>실시간인지 재현인지 정한다. 시간은 밖에서 받는다</summary>
    public sealed class ReplayModeState
    {
        readonly double m_TimeoutSec;
        readonly double m_SeekWindowSec;
        double m_LastControlAt;
        double m_SeekUntil = double.NegativeInfinity;

        /// <param name="timeoutSec">이 시간 동안 control 이 없으면 대시보드가 닫힌 것으로 보고 실시간으로 돌아간다</param>
        /// <param name="seekWindowSec">시점 이동 직후 이 시간 동안 온 값은 바로 그 자세로 옮긴다</param>
        public ReplayModeState(double timeoutSec, double seekWindowSec)
        {
            m_TimeoutSec = timeoutSec;
            m_SeekWindowSec = seekWindowSec;
        }

        public bool IsReplaying { get; private set; }

        /// <summary>마지막으로 받은 값. 실시간이면 null</summary>
        public ReplayControl Current { get; private set; }

        public bool IsSeeking(double now) => IsReplaying && now <= m_SeekUntil;

        public ReplayChange Apply(ReplayControl control, double now)
        {
            if (control == null) return ReplayChange.None;
            if (string.IsNullOrEmpty(control.run_id)) return Exit();

            m_LastControlAt = now;
            Current = control;
            // 제어와 자세는 다른 토픽이라 도착 순서가 바뀔 수 있어 잠깐 동안 계속 '이동'으로 본다.
            if (control.seeking) m_SeekUntil = now + m_SeekWindowSec;
            if (IsReplaying) return ReplayChange.None;
            IsReplaying = true;
            return ReplayChange.Entered;
        }

        /// <summary>control 이 끊겼는지 확인한다</summary>
        public ReplayChange Expire(double now) =>
            IsReplaying && now - m_LastControlAt > m_TimeoutSec ? Exit() : ReplayChange.None;

        ReplayChange Exit()
        {
            m_SeekUntil = double.NegativeInfinity;
            Current = null;
            if (!IsReplaying) return ReplayChange.None;
            IsReplaying = false;
            return ReplayChange.Exited;
        }
    }
}
