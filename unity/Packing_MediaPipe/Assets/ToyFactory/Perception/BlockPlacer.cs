// 인식 결과(GET /perception/latest 와 같은 JSON)를 읽어 블록을 FR5 앞에 놓는다.
// 서버에서 받을 때는 PerceptionPoller 가 Show 를 부른다. Json 필드의 파일은 서버 없이 확인할 때 쓴다.
using System;
using System.Collections.Generic;
using UnityEngine;
#if UNITY_EDITOR
using UnityEditor;
#endif

namespace ToyFactory.Perception
{
    // 아래 세 클래스의 필드 이름은 서버 JSON 의 키와 같아야 JsonUtility 가 읽는다.
    [Serializable]
    public class PerceptionResponse
    {
        public Streams streams;

        [Serializable]
        public class Streams
        {
            public DetectionStream detections;
        }

        [Serializable]
        public class DetectionStream
        {
            public DetectionData data;
            public bool stale;
        }

        [Serializable]
        public class DetectionData
        {
            public bool tcp_relative;
            public Detection[] detections;
        }

        /// <summary>서버가 지금 보고 있는 결과인가. 비어 있어도 최신이면 과일이 없다는 뜻이다.</summary>
        public bool IsFresh => streams?.detections != null && !streams.detections.stale
            && streams.detections.data?.detections != null;

        /// <summary>종류가 불확실한 것까지 포함해 이번에 본 과일 종류. 불확실해도 그 자리에 무언가 있다.</summary>
        public HashSet<string> SeenClasses()
        {
            var seen = new HashSet<string>();
            if (!IsFresh) return seen;

            foreach (Detection detection in streams.detections.data.detections)
                if (detection?.@class != null) seen.Add(detection.@class);
            return seen;
        }

        /// <summary>화면에 놓아도 되는 인식 결과만 고른다.</summary> 오래됐거나 종류가 불확실하거나 위치가 깨진 것은 뺀다.</summary>
        public List<Detection> Usable()
        {
            var usable = new List<Detection>();
            DetectionStream stream = streams?.detections;
            if (stream == null || stream.stale || stream.data?.detections == null) return usable;

            foreach (Detection detection in stream.data.detections)
                if (detection != null && detection.color_status != "uncertain"
                    && detection.relative_position_m != null && detection.relative_position_m.Length == 3)
                    usable.Add(detection);
            return usable;
        }

        /// <summary>과일은 종류마다 하나다. 같은 종류가 여러 번 오면 잘못 본 것이므로 신뢰도가 가장 높은 것만 남긴다.</summary>
        public ICollection<Detection> BestPerClass()
        {
            var best = new Dictionary<string, Detection>();
            foreach (Detection detection in Usable())
            {
                if (detection.@class == null) continue;

                if (!best.TryGetValue(detection.@class, out Detection current) || detection.confidence > current.confidence)
                    best[detection.@class] = detection;
            }

            return best.Values;
        }
    }

    [Serializable]
    public class Detection
    {
        public string @class;
        public double confidence;
        public string color_status;
        public double[] relative_position_m;
    }

    [AddComponentMenu("ToyFactory/Block Placer")]
    public class BlockPlacer : MonoBehaviour, IPerceptionView
    {
        [Serializable]
        class BlockPrefab
        {
            public string className;
            public GameObject prefab;

            public BlockPrefab(string className, GameObject prefab)
            {
                this.className = className;
                this.prefab = prefab;
            }
        }

        [Header("연결")]
        [SerializeField] TextAsset m_Json;
        [Tooltip("FR5 의 base_link. LIMO 의 base_link 가 아니다.")]
        [SerializeField] Transform m_BaseLink;
        [SerializeField] BlockPrefab[] m_Prefabs;

        [Header("카메라 보정값 (ros/vision/handeye.json)")]
        [Tooltip("R_tc 를 위에서부터 이어 붙인 값 9개")]
        [SerializeField] double[] m_CameraToTcp =
        {
            -0.9884723329778191, -0.1238602558763904, -0.08706942030140435,
            0.015614936264760113, -0.6554242061312787, 0.7550995191248837,
            -0.15059422533030603, 0.7450353998511872, 0.6498027641259666,
        };
        [Tooltip("t_c [mm]")]
        [SerializeField] Vector3 m_CameraInTcpMm = new Vector3(2.7763209f, -67.928503f, -76.544136f);

        [Header("촬영 자세")]
        [Tooltip("연결하면 현재 로봇 자세를 쓴다. 비우면 아래 고정값(가짜 데이터 확인용)을 쓴다.")]
        [SerializeField] CapturePoseSource m_PoseSource;
        [Tooltip("taught_poses.csv 의 scan_workbox_r")]
        [SerializeField] Vector3 m_TcpPositionMm = new Vector3(803.847f, -92.413f, 324.898f);
        [SerializeField] Vector3 m_TcpRotationDeg = new Vector3(-165.946f, 10.411f, -109.292f);

        [Header("치운 과일")]
        [Tooltip("카메라에 보여야 하는 자리의 과일이 안 보이면 블록을 지운다")]
        [SerializeField] bool m_RemoveMissing = true;
        [Tooltip("연속으로 이 횟수만큼 안 보이면 지운다")]
        [SerializeField, Min(1)] int m_MissLimit = 3;
        [SerializeField] CameraSettings m_Camera = new CameraSettings();

        [Header("실물 높이 보정")]
        [Tooltip("컨트롤러 공구 좌표계 2번(162.487 mm)이 실측 손가락 끝(146 mm)보다 긴 만큼 [mm]. " +
                 "바닥·재료 높이는 2번으로 잰 값이라 이만큼 낮으므로 화면에서만 올려 놓는다")]
        [SerializeField] float m_ToolLengthExcessMm = 16.487f;

        [Header("확인용")]
        [Tooltip("디버그용. TCP 위치에 작은 공을 보인다. 실시간 값(FR5 TCP Marker Feed)이 있으면 따라가고, 없으면 촬영 자세에 둔다. 공이 그리퍼 끝에 보이면 좌표가 맞는 것이다. Play 중에도 켜고 끌 수 있다.")]
        [SerializeField] bool m_ShowTcpMarker = false;
        [SerializeField] float m_TcpMarkerSize = 0.02f;

        [Header("로봇이 든 과일")]
        [Tooltip("Base Link 아래에서 이 이름의 링크에 든 과일을 붙인다")]
        [SerializeField] string m_HandName = "tool_Link";
        [Tooltip("그 링크 기준의 공구 좌표계 2번 TCP (-0.68, -2.932, 162.487 mm). 모델과 실물의 TCP 를 비교할 때 쓴다")]
        [SerializeField] Vector3 m_GripPointInHand = new Vector3(0.002932f, 0.162487f, -0.00068f);
        [Tooltip("그 링크 기준으로 든 과일의 바닥을 두는 곳. 놓는 자세(TCP z 84)에서 실물이 칸 바닥보다 약 5 mm 떠 있는 것에 맞춘 값으로, 손가락 끝(146 mm)보다 8.5 mm 앞이다")]
        [SerializeField] Vector3 m_HeldBottomInHand = new Vector3(0.002932f, 0.1545f, -0.00068f);

        class PlacedBlock
        {
            public readonly GameObject Block;
            Vector3 m_Top;

            /// <summary>과일 윗면의 베이스 좌표</summary>
            public Vector3Mm BasePosition { get; private set; }

            public PlacedBlock(GameObject block, Vector3 top, Vector3Mm basePosition)
            {
                Block = block;
                m_Top = top;
                BasePosition = basePosition;
            }

            // 만들 때 맞춘 높이 차이가 유지되도록 윗면이 옮겨 간 만큼만 움직인다.
            public void MoveTo(Vector3 top, Vector3Mm basePosition)
            {
                BasePosition = basePosition;
                Block.transform.position += top - m_Top;
                m_Top = top;
            }
        }

        // 과일은 종류마다 하나라서 종류 이름으로 블록을 찾는다.
        readonly Dictionary<string, PlacedBlock> m_Placed = new Dictionary<string, PlacedBlock>();
        GameObject m_Marker;
        Vector3? m_MarkerPosition;
        bool m_HasLiveTcp;
        GameObject m_Held;
        string m_HeldName;
        // 그리퍼가 닫히는 것만 보고 든 과일의 원래 자리. 집었다는 알림이 오면 비운다.
        (PlacedBlock Record, Transform Parent, Vector3 Position, Quaternion Rotation)? m_Grab;
        // 손가락이 내려오고 있어 그 사이로 옮겨 둔 작업박스 과일. Home 은 옮기기 전의 자리다.
        (string Name, PlacedBlock Record, Vector3 Home, Quaternion Rotation, Bounds Bounds)? m_Aim;
        string m_PoseProblem;
        AbsenceTracker m_Absence;

        void Start()
        {
            if (m_BaseLink == null)
            {
                Debug.LogError($"{name}: Base Link 를 연결해야 합니다", this);
                return;
            }

            // Json 은 서버 없이 확인할 때만 넣는다. 비우면 Show 로 받은 것만 놓는다.
            if (m_Json != null) Show(m_Json.text);
        }

        /// <summary>
        /// 응답에 맞춰 블록을 갱신한다. 이미 있는 블록은 옮기고 새 과일만 만든다.
        /// 응답에 없는 블록은 팔이 다른 곳을 보는 것일 수 있어 남기고, 보여야 하는 자리에서 계속 안 보이면 지운다.
        /// </summary>
        public void Show(string json)
        {
            PerceptionResponse response = JsonUtility.FromJson<PerceptionResponse>(json);
            if (response == null) return;

            // 자세를 모르면 위치가 틀리므로 놓지 않고 이전 블록을 남긴다.
            if (!TryGetCapturePose(out CapturePose pose)) return;

            var converter = new CameraToBaseConverter(RotationMatrix.FromRows(m_CameraToTcp),
                ToMm(m_CameraInTcpMm), pose.Position, pose.Rotation);

            foreach (Detection detection in response.BestPerClass())
            {
                double[] p = detection.relative_position_m;
                Vector3Mm position = converter.Convert(p[0], p[1], p[2], response.streams.detections.data.tcp_relative);
                Place(detection.@class, position);
            }

            if (m_RemoveMissing && response.IsFresh) RemoveMissing(response.SeenClasses(), pose);
            UpdateTcpMarker(ToWorld(pose.Position));
        }

        /// <summary>
        /// 작업박스 전체를 본 결과에 맞춘다. 좌표가 이미 베이스 기준이라 카메라 보정과 촬영 자세는 쓰지 않는다.
        /// 목록에 없는 블록은 박스에 없는 것이므로 지운다.
        /// </summary>
        public void ShowWorkbox(IEnumerable<WorkboxItem> items)
        {
            if (m_BaseLink == null) return;

            var seen = new HashSet<string>();
            foreach (WorkboxItem item in items)
            {
                var position = new Vector3Mm(item.x, item.y, item.z);
                if (Place(item.fruit, position)) seen.Add(item.fruit);
            }

            foreach (string className in new List<string>(m_Placed.Keys))
                if (!seen.Contains(className)) RemoveFromBox(className);

            // 공은 촬영 자세의 TCP 확인용이라 자세를 알 때만 놓는다.
            if (TryGetCapturePose(out CapturePose pose)) UpdateTcpMarker(ToWorld(pose.Position));
        }

        /// <summary>
        /// 작업박스의 과일을 그리퍼에 붙여 팔과 함께 움직이게 한다. 본 적 없는 과일이면 새로 만든다.
        /// 그리퍼 링크를 찾지 못하면 작업박스에서 치우기만 한다.
        /// </summary>
        public void PickUp(string className)
        {
            Transform hand = FindHand();
            if (hand == null)
            {
                Debug.LogWarning($"{name}: Base Link 아래에 '{m_HandName}' 이 없어 과일을 들 수 없습니다", this);
                Remove(className);
                return;
            }

            // 같은 알림이 다시 와도 이미 든 것을 그대로 둔다. 닫히는 것을 보고 먼저 든 것이면 이제 확정한다.
            if (m_Held != null && m_HeldName == className)
            {
                m_Grab = null;
                return;
            }

            // 닫히는 것을 보고 다른 과일을 들었으면 잘못 고른 것이라 제자리에 돌려놓는다.
            ReturnAim();
            ReturnGrab();
            DropHeld();

            if (m_Placed.TryGetValue(className, out PlacedBlock placed) && placed.Block != null)
            {
                m_Held = placed.Block;
                m_Placed.Remove(className);
                m_Held.transform.SetParent(hand, true);
            }
            else
            {
                // 상자에 없던 과일은 씬 기준의 원래 방향으로 만든다.
                m_Held = CreateDisplayBlock(className, hand);
                if (m_Held == null) return;
                m_Held.transform.rotation = PrefabFor(className).transform.rotation;
            }

            m_HeldName = className;
            SquareWithHand(m_Held.transform, hand, PrefabFor(className));
            if (TryGetBounds(m_Held, out Bounds bounds))
            {
                // 과일마다 키가 달라 중심이 아니라 공구 방향의 끝면을 맞춘다. 그래야 키 큰 과일이 바닥을 뚫지 않는다.
                Vector3 down = hand.up;
                float half = Vector3.Dot(bounds.extents, new Vector3(Mathf.Abs(down.x), Mathf.Abs(down.y), Mathf.Abs(down.z)));
                m_Held.transform.position += hand.TransformPoint(m_HeldBottomInHand) - down * half - bounds.center;
            }
        }

        /// <summary>닫히는 것을 보고 들었지만 아직 집었다는 알림이 없는 과일이 있는지</summary>
        public bool HasUnconfirmedGrab => m_Grab != null;

        /// <summary>지금 손가락 사이로 옮겨 둔 과일의 이름. 없으면 null</summary>
        public string AimedName => m_Aim?.Name;

        /// <summary>
        /// 손가락이 작업박스의 과일로 내려오면 그 과일을 두 손가락 가운데로 옮긴다 (높이는 그대로). 실물 로봇은 가까이 가서
        /// 위치를 다시 맞추는데 그 값은 오지 않아, 처음 인식한 자리에 두면 손가락이 과일을 뚫는다.
        /// 처음 자리에서 옆으로 maxSide 안, 파지점이 과일 바닥에서 위로 maxHeight [m] 안일 때만이며 벗어나면 돌려놓는다.
        /// </summary>
        /// <param name="step">이번에 옮길 수 있는 최대 거리 [m]</param>
        public void Aim(float maxSide, float maxHeight, float step)
        {
            Transform hand = FindHand();
            if (hand == null || m_Held != null)
            {
                ReturnAim();
                return;
            }

            Vector3 grip = hand.TransformPoint(m_HeldBottomInHand);
            string nearest = null;
            Bounds home = default;
            float nearestSide = maxSide;
            foreach (KeyValuePair<string, PlacedBlock> entry in m_Placed)
            {
                if (entry.Value.Block == null) continue;

                // 이미 옮겨 둔 과일은 옮기기 전의 자리로 따진다.
                Bounds bounds;
                if (m_Aim is var (name, _, _, _, before) && name == entry.Key) bounds = before;
                else if (!TryGetBounds(entry.Value.Block, out bounds)) continue;

                float side = new Vector2(bounds.center.x - grip.x, bounds.center.z - grip.z).magnitude;
                float height = grip.y - bounds.min.y;
                if (side > nearestSide || height > maxHeight || height < -maxHeight) continue;

                nearest = entry.Key;
                nearestSide = side;
                home = bounds;
            }

            if (m_Aim != null && m_Aim?.Name != nearest) ReturnAim();
            if (nearest == null) return;

            PlacedBlock record = m_Placed[nearest];
            Transform block = record.Block.transform;
            if (m_Aim == null) m_Aim = (nearest, record, block.position, block.rotation, home);

            SquareWithHand(block, hand, PrefabFor(nearest));
            if (!TryGetBounds(record.Block, out Bounds now)) return;

            var target = new Vector3(grip.x, now.center.y, grip.z);
            block.position += Vector3.MoveTowards(now.center, target, step) - now.center;
        }

        /// <summary>옮겨 둔 과일을 처음 자리로 돌려놓는다.</summary>
        public void ReturnAim()
        {
            if (m_Aim is var (_, record, home, rotation, _) && record.Block != null)
                record.Block.transform.SetPositionAndRotation(home, rotation);
            m_Aim = null;
        }

        /// <summary>
        /// 손가락 사이로 옮겨 둔 과일을 든다. PickUp 이 같은 과일로 확정하기 전까지는 ReturnGrab 으로 돌려놓을 수 있다.
        /// 파지점이 과일 바닥에서 maxHeight [m] 안까지 내려오지 않았으면 false.
        /// </summary>
        public bool TryGrabAimed(float maxHeight)
        {
            Transform hand = FindHand();
            if (hand == null || !(m_Aim is var (name, record, home, rotation, bounds))) return false;
            if (Mathf.Abs(hand.TransformPoint(m_HeldBottomInHand).y - bounds.min.y) > maxHeight) return false;

            var origin = (record, record.Block.transform.parent, home, rotation);
            m_Aim = null;
            PickUp(name);
            m_Grab = origin;
            return true;
        }

        /// <summary>확정되지 않은 채 든 과일을 작업박스의 원래 자리에 돌려놓는다.</summary>
        public void ReturnGrab()
        {
            if (!(m_Grab is var (record, parent, position, rotation)) || m_Held == null) return;

            // 그 사이 새 인식 결과가 같은 과일을 다시 놓았으면 든 것은 지운다.
            if (m_Placed.ContainsKey(m_HeldName))
            {
                DropHeld();
                return;
            }

            m_Held.transform.SetParent(parent, true);
            m_Held.transform.SetPositionAndRotation(position, rotation);
            m_Placed[m_HeldName] = record;
            m_Held = null;
            m_HeldName = null;
            m_Grab = null;
        }

        // 실물은 손가락이 과일의 옆면에 맞춰 잡지만, 작업박스의 과일은 방향을 몰라 기본 방향으로 놓여 있다.
        // 그대로 들면 비스듬한 채 칸에 들어가 모서리가 칸막이를 뚫으므로, 가까운 쪽 옆면을 손에 맞춰 세워 돌린다.
        static void SquareWithHand(Transform block, Transform hand, GameObject prefab)
        {
            Vector3 handAxis = Vector3.ProjectOnPlane(hand.right, Vector3.up);
            Vector3 blockAxis = Vector3.ProjectOnPlane(
                block.rotation * Quaternion.Inverse(prefab.transform.rotation) * Vector3.right, Vector3.up);
            if (handAxis.sqrMagnitude < 0.01f || blockAxis.sqrMagnitude < 0.01f) return;

            float turn = Vector3.SignedAngle(blockAxis, handAxis, Vector3.up);
            turn -= 90f * Mathf.Round(turn / 90f);
            block.rotation = Quaternion.AngleAxis(turn, Vector3.up) * block.rotation;
        }

        /// <summary>그리퍼에 든 과일이 className 이면 그 바닥 가운데의 월드 좌표를 준다.</summary>
        public bool TryGetHeldBottom(string className, out Vector3 bottom)
        {
            bottom = default;
            if (m_Held == null || m_HeldName != className || !TryGetBounds(m_Held, out Bounds bounds)) return false;

            bottom = new Vector3(bounds.center.x, bounds.min.y, bounds.center.z);
            return true;
        }

        [Tooltip("가져와 든 과일을 놓을 때 꼬챙이 축에서 옆으로 이 거리 [m] 안이면 꼬챙이에 꽂는다")]
        [SerializeField, Min(0f)] float m_SkewerSideM = 0.04f;

        // 작업박스 밖에서 가져와 든 과일(키트박스)과, 그리퍼를 열어 그 자리에 두고 온 과일들(꼬챙이).
        GameObject m_Taken;
        readonly List<GameObject> m_Left = new List<GameObject>();

        /// <summary>작업박스 밖의 과일을 들고 있는지</summary>
        public bool HoldsTaken => m_Taken != null;

        /// <summary>지금의 파지점(월드 좌표). 손 링크가 없으면 false.</summary>
        public bool TryGetGripPoint(out Vector3 grip)
        {
            Transform hand = FindHand();
            grip = hand == null ? default : hand.TransformPoint(m_HeldBottomInHand);
            return hand != null;
        }

        /// <summary>씬에 이미 있는 과일을 두 손가락 가운데로 옮겨 든다 (높이와 방향은 그대로). 이미 든 것이 있으면 false.</summary>
        public bool TryTake(GameObject block)
        {
            Transform hand = FindHand();
            if (hand == null || block == null || m_Held != null || m_Taken != null) return false;

            if (TryGetBounds(block, out Bounds bounds))
            {
                Vector3 grip = hand.TransformPoint(m_HeldBottomInHand);
                block.transform.position += new Vector3(grip.x - bounds.center.x, 0f, grip.z - bounds.center.z);
            }

            block.transform.SetParent(hand, true);
            m_Taken = block;
            return true;
        }

        /// <summary>
        /// 가져와 든 과일에서 손을 뗀다. 꼬챙이 위(옆으로 m_SkewerSideM 안)면 막대를 따라 떨어지고, 아니면 지금 자리에 둔다.
        /// </summary>
        /// <returns>꼬챙이에 꽂혔으면 true</returns>
        public bool LeaveTaken()
        {
            if (m_Taken == null) return false;

            m_Taken.transform.SetParent(transform, true);
            bool onSkewer = SkewerFall.TryDrop(m_Taken, m_SkewerSideM);
            m_Left.Add(m_Taken);
            m_Taken = null;
            return onSkewer;
        }

        /// <summary>두고 온 과일과 가져와 든 과일을 모두 없앤다. 새 키팅을 시작할 때 부른다.</summary>
        public void ClearTaken()
        {
            LeaveTaken();
            foreach (GameObject block in m_Left)
                if (block != null) Discard(block);
            m_Left.Clear();
        }

        /// <summary>든 과일이 className 이면 프리팹의 기본 방향에서 얼마나 돌아가 있는지 준다.</summary>
        public bool TryGetHeldTurn(string className, out Quaternion turn)
        {
            turn = Quaternion.identity;
            if (m_Held == null || m_HeldName != className) return false;

            turn = m_Held.transform.rotation * Quaternion.Inverse(PrefabFor(className).transform.rotation);
            return true;
        }

        /// <summary>작업박스에 있든 그리퍼에 들려 있든 그 과일을 없앤다.</summary>
        public void Remove(string className)
        {
            if (m_Aim?.Name == className) m_Aim = null;
            RemoveFromBox(className);
            if (m_HeldName == className) DropHeld();
        }

        void DropHeld()
        {
            if (m_Held != null) Destroy(m_Held);
            m_Held = null;
            m_HeldName = null;
            m_Grab = null;
        }

        Transform FindHand()
        {
            if (m_BaseLink == null) return null;

            foreach (Transform part in m_BaseLink.GetComponentsInChildren<Transform>())
                if (part.name == m_HandName) return part;
            return null;
        }

        /// <summary>보이는 모양 전체를 감싸는 상자. 보이는 것이 없으면 false.</summary>
        internal static bool TryGetBounds(GameObject block, out Bounds bounds)
        {
            Renderer[] renderers = block.GetComponentsInChildren<Renderer>();
            bounds = renderers.Length > 0 ? renderers[0].bounds : default;
            foreach (Renderer part in renderers) bounds.Encapsulate(part.bounds);
            return renderers.Length > 0;
        }

        void RemoveFromBox(string className)
        {
            if (!m_Placed.TryGetValue(className, out PlacedBlock placed)) return;

            Destroy(placed.Block);
            m_Placed.Remove(className);
        }

        /// <summary>
        /// 보여 주기만 하는 블록을 parent 아래에 하나 만든다. 위치 갱신과 삭제는 부른 쪽이 맡는다.
        /// 종류에 맞는 프리팹이 없으면 null.
        /// </summary>
        public GameObject CreateDisplayBlock(string className, Transform parent)
        {
            GameObject prefab = PrefabFor(className);
            if (prefab == null)
            {
                Debug.LogWarning($"{name}: '{className}' 에 연결된 프리팹이 없습니다", this);
                return null;
            }

            // 물리 부품을 꺼 두기만 하면 LIMO 처럼 움직이는 부모를 따라가지 않을 수 있어, 보이는 모양만 옮겨 담는다.
            GameObject source = Spawn(prefab, parent.position, parent.rotation * prefab.transform.rotation, transform);
            GameObject block = CopyVisuals(source);
            Discard(source);
            block.transform.SetParent(parent, true);
            return block;
        }

        // 물리·충돌·스크립트 없이 메시만 가진 사본. 위치와 방향은 source 와 같다.
        static GameObject CopyVisuals(GameObject source)
        {
            var root = new GameObject(source.name.Replace("(Clone)", ""));
            root.transform.SetPositionAndRotation(source.transform.position, source.transform.rotation);
            foreach (MeshRenderer renderer in source.GetComponentsInChildren<MeshRenderer>())
            {
                if (!renderer.enabled || !renderer.TryGetComponent(out MeshFilter filter)) continue;

                var part = new GameObject(renderer.name);
                part.transform.SetPositionAndRotation(renderer.transform.position, renderer.transform.rotation);
                part.transform.localScale = renderer.transform.lossyScale;
                part.transform.SetParent(root.transform, true);
                part.AddComponent<MeshFilter>().sharedMesh = filter.sharedMesh;
                part.AddComponent<MeshRenderer>().sharedMaterials = renderer.sharedMaterials;
            }
            return root;
        }

        static void Discard(GameObject block)
        {
            // Destroy 는 프레임 끝에야 없애므로, 그동안 보이거나 크기 계산에 섞이지 않게 먼저 끈다.
            block.SetActive(false);
            if (Application.isPlaying) Destroy(block);
            else DestroyImmediate(block);
        }

        // 있는 블록은 옮기고 없으면 만든다. position 은 과일 윗면의 베이스 좌표다.
        bool Place(string className, Vector3Mm position)
        {
            GameObject prefab = PrefabFor(className);
            if (prefab == null)
            {
                Debug.LogWarning($"{name}: '{className}' 에 연결된 프리팹이 없습니다", this);
                return false;
            }

            // 보이는 위치만 올린다. 카메라에 보이는지는 잰 좌표 그대로 따진다.
            Vector3 top = ToWorld(position + new Vector3Mm(0, 0, m_ToolLengthExcessMm));

            // 밖에서 지운 블록은 다시 만든다.
            if (m_Placed.TryGetValue(className, out PlacedBlock placed) && placed.Block != null)
                placed.MoveTo(top, position);
            else
                m_Placed[className] = Create(prefab, top, position);
            return true;
        }

        void RemoveMissing(HashSet<string> seen, CapturePose pose)
        {
            m_Absence ??= new AbsenceTracker(m_MissLimit);
            var view = new CameraView(RotationMatrix.FromRows(m_CameraToTcp), ToMm(m_CameraInTcpMm), m_Camera);

            // 도는 동안 지우므로 종류 목록을 복사해 둔다.
            foreach (string className in new List<string>(m_Placed.Keys))
            {
                PlacedBlock placed = m_Placed[className];
                if (m_Absence.Observe(className, seen.Contains(className), view.Sees(pose, placed.BasePosition)))
                    RemoveFromBox(className);
            }
        }

        bool TryGetCapturePose(out CapturePose pose)
        {
            if (m_PoseSource == null)
            {
                pose = new CapturePose(ToMm(m_TcpPositionMm),
                    RotationMatrix.FromFixedXyzDegrees(m_TcpRotationDeg.x, m_TcpRotationDeg.y, m_TcpRotationDeg.z));
                return true;
            }

            bool found = m_PoseSource.TryGetPose(out pose, out string reason);
            // 요청마다 불리므로 까닭이 바뀔 때만 알린다.
            if (!found && reason != m_PoseProblem)
                Debug.LogWarning($"[ToyFactory] {reason}. 블록을 갱신하지 않습니다", this);
            m_PoseProblem = reason;
            return found;
        }

        static Vector3Mm ToMm(Vector3 v) => new Vector3Mm(v.x, v.y, v.z);

        Vector3 ToWorld(Vector3Mm basePosition) => m_BaseLink.TransformPoint(basePosition.ToUnityLocal());

        GameObject PrefabFor(string className)
        {
            if (m_Prefabs == null) return null;

            foreach (BlockPrefab entry in m_Prefabs)
                if (entry.className == className) return entry.prefab;
            return null;
        }

        // 인식 위치는 블록의 윗면이고 프리팹마다 기준점 높이가 달라, 보이는 모양의 꼭대기를 그 높이에 맞춘다.
        PlacedBlock Create(GameObject prefab, Vector3 top, Vector3Mm basePosition)
        {
            GameObject block = Spawn(prefab, top, prefab.transform.rotation, transform);

            if (TryGetBounds(block, out Bounds bounds))
                block.transform.position += Vector3.up * (top.y - bounds.max.y);

            return new PlacedBlock(block, top, basePosition);
        }

        static GameObject Spawn(GameObject prefab, Vector3 position, Quaternion rotation, Transform parent)
        {
            GameObject block = Instantiate(prefab, position, rotation, parent);

            // URDF 임포터가 붙인 조작 스크립트는 블록마다 매 프레임 입력 오류를 낸다. 첫 프레임 전에 끄면 실행되지 않는다.
            foreach (MonoBehaviour script in block.GetComponentsInChildren<MonoBehaviour>()) script.enabled = false;

            // 보여 주기만 하는 블록이다. 물리가 켜져 있으면 떨어지거나 로봇과 부딪혀 실물 위치에서 벗어난다.
            foreach (Rigidbody body in block.GetComponentsInChildren<Rigidbody>()) body.isKinematic = true;
            // URDF 로 들여온 프리팹은 ArticulationBody 를 쓴다. 켜져 있으면 아래에서 옮긴 위치도 물리가 되돌린다.
            foreach (ArticulationBody body in block.GetComponentsInChildren<ArticulationBody>()) body.enabled = false;
            foreach (Collider part in block.GetComponentsInChildren<Collider>()) part.enabled = false;

            return block;
        }

        /// <summary>디버그용 공을 지금의 TCP 위치(FR5 베이스 좌표)로 옮긴다. 한 번 부르면 촬영 자세는 더 이상 쓰지 않는다.</summary>
        public void ShowLiveTcp(Vector3Mm basePosition)
        {
            if (m_BaseLink == null) return;

            m_HasLiveTcp = true;
            m_MarkerPosition = ToWorld(basePosition);
            RefreshTcpMarker();
        }

        /// <summary>지금의 TCP 를 보일 수 없을 때 공을 치운다.</summary>
        public void HideLiveTcp()
        {
            m_HasLiveTcp = true;
            m_MarkerPosition = null;
            RefreshTcpMarker();
        }

        /// <summary>화면의 로봇 모델에서 그리퍼가 잡는 지점(FR5 베이스 좌표). 그리퍼 링크를 찾지 못하면 false.</summary>
        public bool TryGetModelTcp(out Vector3Mm basePosition)
        {
            Transform hand = FindHand();
            if (hand == null)
            {
                basePosition = default;
                return false;
            }

            basePosition = Vector3Mm.FromUnityLocal(m_BaseLink.InverseTransformPoint(hand.TransformPoint(m_GripPointInHand)));
            return true;
        }

        /// <summary>FR5 베이스 좌표를 씬의 월드 좌표로 바꾼다. Base Link 가 없으면 false.</summary>
        public bool TryBaseToWorld(Vector3Mm basePosition, out Vector3 world)
        {
            world = m_BaseLink == null ? default : ToWorld(basePosition);
            return m_BaseLink != null;
        }

        // 촬영 자세의 TCP. 실시간 값이 없을 때(가짜 데이터 확인 등)만 쓴다.
        // 숨겨 둔 동안에도 위치는 기억해, 나중에 켜면 다음 인식 결과를 기다리지 않고 바로 보이게 한다.
        void UpdateTcpMarker(Vector3 position)
        {
            if (m_HasLiveTcp) return;

            m_MarkerPosition = position;
            RefreshTcpMarker();
        }

        // Play 중에 Inspector 에서 켜고 끈 것을 바로 반영한다.
        void Update() => RefreshTcpMarker();

        void RefreshTcpMarker()
        {
            if (!m_ShowTcpMarker || m_MarkerPosition == null)
            {
                if (m_Marker != null) Destroy(m_Marker);
                m_Marker = null;
                return;
            }

            if (m_Marker == null)
            {
                m_Marker = GameObject.CreatePrimitive(PrimitiveType.Sphere);
                m_Marker.name = "TcpMarker";
                m_Marker.GetComponent<Collider>().enabled = false;
                m_Marker.transform.SetParent(transform, true);
            }

            m_Marker.transform.position = m_MarkerPosition.Value;
            m_Marker.transform.localScale = Vector3.one * m_TcpMarkerSize;
        }

#if UNITY_EDITOR
        // 컴포넌트를 처음 붙일 때 가짜 데이터와 키팅 프리팹을 채워 둔다. Inspector 에서 바꿀 수 있다.
        void Reset()
        {
            const string root = "Assets/ToyFactory/";
            m_Json = AssetDatabase.LoadAssetAtPath<TextAsset>(root + "Perception/FakeData/perception_latest.json");

            // 왼쪽은 인식 서버의 class (fruit_color.py), 오른쪽은 프리팹 파일 이름
            string[,] names =
            {
                { "strawberry", "strawberry" }, { "watermelon", "watermelon" }, { "blueberry", "blueberry" },
                { "dragonfruit", "dragon_fruit" }, { "lemon", "lemon" }, { "grape", "grape" },
                { "orange", "orange" }, { "pineapple", "pineapple" }, { "kiwi", "kiwi" },
                { "starfruit", "starfruit" },
            };
            m_Prefabs = new BlockPrefab[names.GetLength(0)];
            for (int i = 0; i < m_Prefabs.Length; i++)
                m_Prefabs[i] = new BlockPrefab(names[i, 0],
                    AssetDatabase.LoadAssetAtPath<GameObject>($"{root}Prefabs/Kitting/Prefab/{names[i, 1]}.prefab"));
        }
#endif
    }
}
