namespace ToyFactory.Arm
{
    /// <summary>각도를 바로 맞출 수 있는 팔 관절 하나</summary>
    public interface IArmJoint
    {
        void Snap(float degrees);
    }
}
