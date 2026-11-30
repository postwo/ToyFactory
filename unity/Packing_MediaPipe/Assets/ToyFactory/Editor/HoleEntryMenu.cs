using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using ToyFactory.Blocks;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace ToyFactory.EditorTools
{
    /// <summary>블록 프리팹에 구멍 정답 점을 붙이고, 눈으로 확인할 장면을 만든다.</summary>
    public static class HoleEntryMenu
    {
        const string CatalogPath = "Assets/ToyFactory/Blocks/fruit_blocks.json";
        const string PrefabFolder = "Assets/ToyFactory/Prefabs/Kitting/Prefab/";
        public const string ScenePath = "Assets/Scenes/HoleCheck.unity";

        const float HoleRadius = 0.006f;       // 실측 지름 12 mm (make_pieces.py 의 H)
        const float RimRadius = 0.0064f;       // 구멍 가장자리보다 0.4 mm 바깥의 겉면을 잰다
        const int RimSamples = 64;
        const float Spacing = 0.06f;

        public class Measurement
        {
            public FruitBlockName Name;
            public HoleRim.Entry Top, Bottom;
            public Bounds Bounds;      // 메시 좌표. x = 가로·두께 방향, y = 구멍 축 높이, z = 나머지
            public Matrix4x4 ToRoot;
            public Vector3 AxisInRoot; // B → A 방향 (프리팹 루트 좌표)
        }

        static FruitBlockCatalog Catalog() =>
            FruitBlockCatalog.Parse(AssetDatabase.LoadAssetAtPath<TextAsset>(CatalogPath).text);

        [MenuItem("ToyFactory/블록 구멍 정답 점 붙이기", false, 40)]
        public static void AttachAll()
        {
            var report = new StringBuilder("model,classId,A_h,B_h,distance,height,meshX,meshY,topMin,topMax,botMin,botMax,axisInPrefab,A_local,B_local\n");
            foreach (var m in Attach())
            {
                Func<float, string> mm = v => (v * 1000f).ToString("F2", System.Globalization.CultureInfo.InvariantCulture);
                Func<float, string> local = h => (m.ToRoot.MultiplyPoint3x4(new Vector3(0f, 0f, h)) * 1000f)
                    .ToString("F2").Replace(",", "");
                report.AppendLine(string.Join(",", m.Name.model, m.Name.classId, mm(m.Top.Mean), mm(m.Bottom.Mean),
                    mm(m.Top.Mean - m.Bottom.Mean), mm(m.Bounds.size.y), mm(m.Bounds.size.x), mm(m.Bounds.size.z),
                    mm(m.Top.Min), mm(m.Top.Max), mm(m.Bottom.Min), mm(m.Bottom.Max),
                    Vector3Int.RoundToInt(m.AxisInRoot).ToString().Replace(",", ""), local(m.Top.Mean), local(m.Bottom.Mean)));
            }
            Debug.Log("[ToyFactory] 구멍 정답 점 (mm)\n" + report);
        }

        public static List<Measurement> Attach()
        {
            var results = new List<Measurement>();
            foreach (var block in Catalog().blocks)
            {
                string path = PrefabFolder + block.prefab + ".prefab";
                GameObject root = PrefabUtility.LoadPrefabContents(path);
                try
                {
                    var m = Measure(root, block);
                    Transform a = Child(root.transform, HoleEntries.EntryAName);
                    Transform b = Child(root.transform, HoleEntries.EntryBName);
                    a.localPosition = m.ToRoot.MultiplyPoint3x4(new Vector3(0f, 0f, m.Top.Mean));
                    b.localPosition = m.ToRoot.MultiplyPoint3x4(new Vector3(0f, 0f, m.Bottom.Mean));
                    // 각 점의 +Y 가 블록 밖을 향하게 둔다.
                    Vector3 outward = (a.localPosition - b.localPosition).normalized;
                    a.localRotation = Quaternion.FromToRotation(Vector3.up, outward);
                    b.localRotation = Quaternion.FromToRotation(Vector3.up, -outward);
                    var entries = root.GetComponent<HoleEntries>();
                    if (entries == null) entries = root.AddComponent<HoleEntries>();
                    entries.Bind(a, b);
                    PrefabUtility.SaveAsPrefabAsset(root, path);
                    results.Add(m);
                }
                finally
                {
                    PrefabUtility.UnloadPrefabContents(root);
                }
            }
            AssetDatabase.SaveAssets();
            return results;
        }

        static Transform Child(Transform parent, string name)
        {
            Transform child = parent.Find(name);
            if (child != null) return child;
            child = new GameObject(name).transform;
            child.SetParent(parent, false);
            return child;
        }

        static MeshFilter FindMesh(GameObject root, FruitBlockName block)
        {
            return root.GetComponentsInChildren<MeshFilter>(true).SingleOrDefault(f =>
                    AssetDatabase.GetAssetPath(f.sharedMesh).EndsWith("/" + block.model + ".dae"))
                ?? throw new InvalidOperationException($"{block.prefab}: {block.model}.dae 메시가 없습니다");
        }

        /// <summary>
        /// 메시 좌표에서 잰다. 모형의 구멍 축은 메시의 +Z 이고, 프리팹 안에서 메시가 돌아간 방향은 블록마다 다를 수 있다.
        /// </summary>
        static Measurement Measure(GameObject root, FruitBlockName block)
        {
            MeshFilter filter = FindMesh(root, block);
            Matrix4x4 toRoot = root.transform.worldToLocalMatrix * filter.transform.localToWorldMatrix;
            if (Mathf.Abs(toRoot.lossyScale.x - 1f) > 1e-4f || Mathf.Abs(toRoot.lossyScale.y - 1f) > 1e-4f
                || Mathf.Abs(toRoot.lossyScale.z - 1f) > 1e-4f)
                throw new InvalidOperationException($"{block.prefab}: 메시 크기 배율이 1 이 아닙니다");

            // HoleRim 은 +Y 축 기준이라 구멍 축(Z)과 Y 를 맞바꿔 넘긴다.
            Vector3[] v = filter.sharedMesh.vertices.Select(p => new Vector3(p.x, p.z, p.y)).ToArray();
            int[] t = filter.sharedMesh.triangles;
            var bounds = new Bounds(v[t[0]], Vector3.zero);
            foreach (int i in t) bounds.Encapsulate(v[i]);

            // 축이 정말 구멍이면, 구멍 안쪽의 직선들은 메시와 만나지 않는다.
            float inner = HoleRadius * 0.8f;
            for (int i = 0; i <= 16; i++)
            {
                float angle = 2f * Mathf.PI * i / 16f;
                float r = i == 16 ? 0f : inner;
                if (HoleRim.TryOuterHeight(v, t, r * Mathf.Cos(angle), r * Mathf.Sin(angle), 1, out _))
                    throw new InvalidOperationException($"{block.prefab}: 메시 +Z 축이 관통 구멍이 아닙니다");
            }

            return new Measurement
            {
                Name = block,
                Top = HoleRim.Measure(v, t, RimRadius, RimSamples, 1),
                Bottom = HoleRim.Measure(v, t, RimRadius, RimSamples, -1),
                Bounds = bounds,
                ToRoot = toRoot,
                AxisInRoot = toRoot.MultiplyVector(Vector3.forward).normalized,
            };
        }

        [MenuItem("ToyFactory/블록 구멍 확인 장면 만들기", false, 41)]
        public static void BuildScene()
        {
            if (EditorApplication.isPlaying) throw new InvalidOperationException("Play 를 멈춘 뒤 실행하세요");
            if (!Application.isBatchMode && !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;

            var scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
            var blocks = Catalog().blocks;
            for (int i = 0; i < blocks.Length; i++)
            {
                var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(PrefabFolder + blocks[i].prefab + ".prefab");
                var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, scene);
                instance.name = $"{i + 1:00}_{blocks[i].classId}({blocks[i].model})";
                instance.transform.position = new Vector3((i - (blocks.Length - 1) * 0.5f) * Spacing, 0f, 0f);
                // 비교하기 쉽게 모두 A 를 위로, 무늬 면을 같은 쪽으로 세운다 (프리팹 자체의 방향은 바꾸지 않는다).
                Transform mesh = FindMesh(instance, blocks[i]).transform;
                Quaternion current = Quaternion.LookRotation(mesh.TransformDirection(Vector3.up),
                    mesh.TransformDirection(Vector3.forward));
                instance.transform.rotation = Quaternion.LookRotation(Vector3.back, Vector3.up)
                    * Quaternion.Inverse(current) * instance.transform.rotation;
                // 확인 장면에는 바닥이 없으므로 Play 해도 떨어지지 않게 고정한다.
                foreach (var body in instance.GetComponentsInChildren<Rigidbody>()) body.isKinematic = true;
                foreach (var body in instance.GetComponentsInChildren<ArticulationBody>()) body.immovable = true;
            }

            var camera = Camera.main;
            camera.transform.position = new Vector3(0f, 0.2f, -0.42f);
            camera.transform.LookAt(Vector3.zero);
            camera.fieldOfView = 55f;
            camera.nearClipPlane = 0.01f;
            EditorSceneManager.SaveScene(scene, ScenePath);
            Debug.Log($"[ToyFactory] 확인 장면 저장: {ScenePath}");
        }
    }
}
