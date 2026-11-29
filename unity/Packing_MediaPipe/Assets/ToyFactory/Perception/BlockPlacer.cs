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
        [Tooltip("taught_poses.csv 의 scan_top")]
        [SerializeField] Vector3 m_TcpPositionMm = new Vector3(-708.155f, -2.332f, 283.85f);
        [SerializeField] Vector3 m_TcpRotationDeg = new Vector3(-147.43f, -7.769f, 77.354f);

        [Header("치운 과일")]
        [Tooltip("카메라에 보여야 하는 자리의 과일이 안 보이면 블록을 지운다")]
        [SerializeField] bool m_RemoveMissing = true;
        [Tooltip("연속으로 이 횟수만큼 안 보이면 지운다")]
        [SerializeField, Min(1)] int m_MissLimit = 3;
        [SerializeField] CameraSettings m_Camera = new CameraSettings();

        [Header("확인용")]
        [Tooltip("TCP 위치에 작은 공을 놓는다. 공이 그리퍼 끝에 보이면 좌표가 맞는 것이다.")]
        [SerializeField] bool m_ShowTcpMarker = true;
        [SerializeField] float m_TcpMarkerSize = 0.02f;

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
                GameObject prefab = PrefabFor(detection.@class);
                if (prefab == null)
                {
                    Debug.LogWarning($"{name}: '{detection.@class}' 에 연결된 프리팹이 없습니다", this);
                    continue;
                }

                double[] p = detection.relative_position_m;
                Vector3Mm position = converter.Convert(p[0], p[1], p[2], response.streams.detections.data.tcp_relative);
                Vector3 top = ToWorld(position);

                // 밖에서 지운 블록은 다시 만든다.
                if (m_Placed.TryGetValue(detection.@class, out PlacedBlock placed) && placed.Block != null)
                    placed.MoveTo(top, position);
                else
                    m_Placed[detection.@class] = Create(prefab, top, position);
            }

            if (m_RemoveMissing && response.IsFresh) RemoveMissing(response.SeenClasses(), pose);
            UpdateTcpMarker(ToWorld(pose.Position));
        }

        void RemoveMissing(HashSet<string> seen, CapturePose pose)
        {
            m_Absence ??= new AbsenceTracker(m_MissLimit);
            var view = new CameraView(RotationMatrix.FromRows(m_CameraToTcp), ToMm(m_CameraInTcpMm), m_Camera);

            // 도는 동안 지우므로 종류 목록을 복사해 둔다.
            foreach (string className in new List<string>(m_Placed.Keys))
            {
                PlacedBlock placed = m_Placed[className];
                if (!m_Absence.Observe(className, seen.Contains(className), view.Sees(pose, placed.BasePosition)))
                    continue;

                Destroy(placed.Block);
                m_Placed.Remove(className);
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
            GameObject block = Instantiate(prefab, top, prefab.transform.rotation, transform);

            // URDF 임포터가 붙인 조작 스크립트는 블록마다 매 프레임 입력 오류를 낸다. 첫 프레임 전에 끄면 실행되지 않는다.
            foreach (MonoBehaviour script in block.GetComponentsInChildren<MonoBehaviour>()) script.enabled = false;

            // 보여 주기만 하는 블록이다. 물리가 켜져 있으면 떨어지거나 로봇과 부딪혀 실물 위치에서 벗어난다.
            foreach (Rigidbody body in block.GetComponentsInChildren<Rigidbody>()) body.isKinematic = true;
            // URDF 로 들여온 프리팹은 ArticulationBody 를 쓴다. 켜져 있으면 아래에서 옮긴 위치도 물리가 되돌린다.
            foreach (ArticulationBody body in block.GetComponentsInChildren<ArticulationBody>()) body.enabled = false;
            foreach (Collider part in block.GetComponentsInChildren<Collider>()) part.enabled = false;

            Renderer[] renderers = block.GetComponentsInChildren<Renderer>();
            if (renderers.Length > 0)
            {
                float highest = float.MinValue;
                foreach (Renderer part in renderers) highest = Mathf.Max(highest, part.bounds.max.y);
                block.transform.position += Vector3.up * (top.y - highest);
            }

            return new PlacedBlock(block, top, basePosition);
        }

        void UpdateTcpMarker(Vector3 position)
        {
            if (!m_ShowTcpMarker)
            {
                if (m_Marker != null) Destroy(m_Marker);
                return;
            }

            if (m_Marker == null)
            {
                m_Marker = GameObject.CreatePrimitive(PrimitiveType.Sphere);
                m_Marker.name = "TcpMarker";
                m_Marker.GetComponent<Collider>().enabled = false;
                m_Marker.transform.SetParent(transform, true);
            }

            m_Marker.transform.position = position;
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
