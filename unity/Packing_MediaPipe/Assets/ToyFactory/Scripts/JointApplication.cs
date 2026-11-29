namespace ToyFactory.Robot
{
    /// <summary>관절 메시지 하나를 모델에 넣을 때의 값. 각도는 드라이브 기준(도)이고 모르는 값은 NaN</summary>
    public struct JointApplication
    {
        /// <summary>(받은 시각 - 메시지의 stamp) ms. stamp 가 없으면 null</summary>
        public float? DelayMs;

        /// <summary>새 목표를 넣기 직전의 목표. 처음 받은 관절은 NaN</summary>
        public float[] PreviousTargetDeg;

        /// <summary>새 목표를 넣기 직전의 모델 관절 각도</summary>
        public float[] ActualDeg;

        public float[] NextTargetDeg;
    }
}
