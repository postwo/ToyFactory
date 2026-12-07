// 실물 FR5 의 관절값(Fr5JointStateSubscriber)으로 지금의 TCP 위치를 계산해 BlockPlacer 의 디버그용 공이 따라가게 한다.
// 공을 보이고 숨기는 것은 BlockPlacer 의 Show Tcp Marker 로 한다.
// Play 중에 컴포넌트 메뉴의 '지금 그리퍼 위치 기록' 을 누르면 화면의 모델과 실물의 TCP 차이를 파일에 남긴다.
// '지금 그리퍼 위치에 키트박스 칸 맞추기' 는 실물이 칸에 내려가 있을 때 씬의 키트박스를 그 자리로 옮긴다.
using System;
using System.Globalization;
using System.IO;
using ToyFactory.Perception;
using UnityEngine;

namespace ToyFactory.Robot
{
    [AddComponentMenu("ToyFactory/FR5 TCP Marker Feed")]
    public class Fr5TcpMarkerFeed : MonoBehaviour
    {
        [SerializeField] BlockPlacer m_Placer;
        [SerializeField] Fr5JointStateSubscriber m_Joints;

        [Tooltip("컨트롤러의 공구 좌표계 2번 X, Y, Z [mm]")]
        [SerializeField] Vector3 m_ToolOffsetMm = new Vector3(-0.68f, -2.932f, 162.487f);

        [Header("오차 기록")]
        [Tooltip("프로젝트 폴더 기준의 기록 파일")]
        [SerializeField] string m_RecordPath = "Logs/tcp_error.csv";

        [Tooltip("기록을 누른 뒤 이 시간(초) 안에 새 관절값이 없으면 기록하지 않는다")]
        [SerializeField, Min(0.1f)] float m_MaxJointAgeSec = 1f;

        [Header("키트박스 맞추기")]
        [SerializeField] KitBoxPlacer m_KitBox;
        [Tooltip("실물 그리퍼가 지금 내려가 있는 칸 번호")]
        [SerializeField, Range(1, 5)] int m_AlignSlot = 1;

        Fr5Kinematics m_Kinematics;
        double? m_ShownTime;
        double? m_RequestedAt;
        Action m_Requested;

        void Reset() => m_Placer = GetComponent<BlockPlacer>();

        void Start()
        {
            if (m_Placer == null || m_Joints == null)
            {
                Debug.LogError($"{name}: Block Placer 와 관절 구독 컴포넌트를 연결해야 합니다", this);
                enabled = false;
                return;
            }

            m_Kinematics = new Fr5Kinematics(new Vector3Mm(m_ToolOffsetMm.x, m_ToolOffsetMm.y, m_ToolOffsetMm.z));
        }

        void Update()
        {
            if (m_RequestedAt is double requestedAt) RunWhenFresh(requestedAt);

            // 재현 중의 모델은 녹화한 자세라 실물의 TCP 를 겹쳐 보이면 어긋난다.
            if (m_Joints.Replaying)
            {
                m_Placer.HideLiveTcp();
                m_ShownTime = null;
                return;
            }

            // 새 관절값이 왔을 때만 다시 계산한다. 끊기면 모델처럼 공도 마지막 자리에 멈춘다.
            if (m_Joints.LastActualDeg == null || m_Joints.LastReceivedRealtime == m_ShownTime) return;

            m_ShownTime = m_Joints.LastReceivedRealtime;
            m_Placer.ShowLiveTcp(m_Kinematics.Solve(m_Joints.LastActualDeg).Position);
        }

        // 실물 값은 컨트롤러 관절값에 공칭 치수를 적용해 계산한 것이다. 자로 잰 위치가 아니다.
        [ContextMenu("지금 그리퍼 위치 기록")]
        void RecordTcp() => Request(WriteRecord);

        [ContextMenu("지금 그리퍼 위치에 키트박스 칸 맞추기")]
        void AlignKitBox() => Request(AlignSlotToTcp);

        void Request(Action action)
        {
            if (!Application.isPlaying || m_Kinematics == null)
            {
                Debug.LogWarning("[ToyFactory] Play 중에만 쓸 수 있습니다", this);
                return;
            }

            // 메뉴가 열려 있는 동안에는 에디터가 메시지를 처리하지 못해 마지막 값이 오래돼 보인다.
            // 여기서 판단하지 않고, 이 뒤에 새 관절값이 들어오면 실행한다.
            m_Requested = action;
            m_RequestedAt = Time.realtimeSinceStartupAsDouble;
        }

        void RunWhenFresh(double requestedAt)
        {
            if (m_Joints.Replaying)
            {
                m_RequestedAt = null;
                Debug.LogWarning("[ToyFactory] 재현 중에는 실행하지 않습니다", this);
                return;
            }

            double? received = m_Joints.LastReceivedRealtime;
            if (m_Joints.LastActualDeg == null || !(received > requestedAt))
            {
                if (Time.realtimeSinceStartupAsDouble - requestedAt <= m_MaxJointAgeSec) return;

                m_RequestedAt = null;
                string last = received is double time
                    ? $"마지막 수신은 {Time.realtimeSinceStartupAsDouble - time:F1}초 전"
                    : "이번 Play 에서 받은 적이 없음";
                Debug.LogWarning($"[ToyFactory] {m_MaxJointAgeSec}초 동안 새 실물 관절값이 없어 실행하지 않습니다 ({last}). "
                    + "ROS 연결, fr5_bridge, fr5_server 를 확인하세요", this);
                return;
            }

            m_RequestedAt = null;
            m_Requested();
        }

        void AlignSlotToTcp()
        {
            Vector3Mm actual = m_Kinematics.Solve(m_Joints.LastActualDeg).Position;
            if (m_KitBox == null || !m_Placer.TryBaseToWorld(actual, out Vector3 world)
                || !m_KitBox.TryAlignSlot(m_AlignSlot, world, out Vector3 moved))
            {
                Debug.LogWarning($"[ToyFactory] Kit Box Placer, 키트박스, {m_AlignSlot}번 칸의 연결을 확인하세요", this);
                return;
            }

            Debug.Log($"[ToyFactory] 키트박스 {m_AlignSlot}번 칸을 실물 TCP {actual} 에 맞췄습니다. "
                + $"수평 이동 {moved.magnitude * 1000f:F1} mm (월드 x {moved.x * 1000f:F1}, z {moved.z * 1000f:F1})", this);
        }

        void WriteRecord()
        {
            if (!m_Placer.TryGetModelTcp(out Vector3Mm model))
            {
                Debug.LogWarning("[ToyFactory] 모델의 그리퍼 링크를 찾지 못해 기록하지 않습니다", this);
                return;
            }

            float[] joints = m_Joints.LastActualDeg;
            Vector3Mm actual = m_Kinematics.Solve(joints).Position;
            double dx = model.X - actual.X, dy = model.Y - actual.Y, dz = model.Z - actual.Z;
            double distance = Math.Sqrt(dx * dx + dy * dy + dz * dz);

            string path = Path.GetFullPath(Path.Combine(Application.dataPath, "..", m_RecordPath));
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            if (!File.Exists(path))
                File.WriteAllLines(path, new[] { "time,j1_deg,j2_deg,j3_deg,j4_deg,j5_deg,j6_deg,"
                    + "actual_x_mm,actual_y_mm,actual_z_mm,unity_x_mm,unity_y_mm,unity_z_mm,dx_mm,dy_mm,dz_mm,distance_mm" });

            var row = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
            foreach (float joint in joints) row += "," + Number(joint);
            foreach (double value in new[] { actual.X, actual.Y, actual.Z, model.X, model.Y, model.Z, dx, dy, dz, distance })
                row += "," + Number(value);
            File.AppendAllLines(path, new[] { row });

            Debug.Log($"[ToyFactory] TCP 실물 {actual}, Unity {model}, 차이 ({dx:F1}, {dy:F1}, {dz:F1}) mm, "
                + $"거리 {distance:F1} mm. 기록: {path}", this);
        }

        static string Number(double value) => value.ToString("F3", CultureInfo.InvariantCulture);
    }
}
