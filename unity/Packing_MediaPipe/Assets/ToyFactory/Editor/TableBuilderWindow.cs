// 작업대·테이블을 미터 단위로 만드는 에디터 창.
// Unity 기본 Cube 는 1x1x1 유닛이므로 localScale 이 곧 미터 치수가 된다.
// 생성 기준은 바닥 y=0 이고, "높이"는 상판 윗면까지의 높이다.
using UnityEditor;
using UnityEngine;

namespace ToyFactory.EditorTools
{
    public class TableBuilderWindow : EditorWindow
    {
        const string k_RootFolder = "Assets/ToyFactory";
        const string k_MatFolder = k_RootFolder + "/Materials";
        const string k_MatPath = k_MatFolder + "/Table.mat";

        string m_Name = "Table";
        float m_WidthX = 0.50f;        // 가로 (X)
        float m_DepthZ = 0.80f;        // 세로 (Z)
        float m_Height = 0.75f;        // 상판 윗면 높이
        float m_TopThickness = 0.04f;  // 상판 두께
        float m_LegThickness = 0.05f;  // 다리 굵기
        bool m_WithLegs = true;

        [MenuItem("ToyFactory/테이블 만들기", false, 10)]
        static void Open()
        {
            var w = GetWindow<TableBuilderWindow>(true, "테이블 만들기", true);
            w.minSize = new Vector2(340f, 280f);
            w.Show();
        }

        void OnGUI()
        {
            EditorGUILayout.Space(4f);
            EditorGUILayout.LabelField("크기 (단위: m)", EditorStyles.boldLabel);

            m_Name = EditorGUILayout.TextField("이름", m_Name);
            m_WidthX = EditorGUILayout.FloatField("가로 X", m_WidthX);
            m_DepthZ = EditorGUILayout.FloatField("세로 Z", m_DepthZ);
            m_Height = EditorGUILayout.FloatField("높이 (상판 윗면)", m_Height);

            EditorGUILayout.Space(4f);
            m_TopThickness = EditorGUILayout.FloatField("상판 두께", m_TopThickness);
            m_WithLegs = EditorGUILayout.Toggle("다리 만들기", m_WithLegs);
            using (new EditorGUI.DisabledScope(!m_WithLegs))
            {
                m_LegThickness = EditorGUILayout.FloatField("다리 굵기", m_LegThickness);
            }

            EditorGUILayout.Space(6f);
            EditorGUILayout.HelpBox(
                string.Format("{0:0.#} x {1:0.#} cm, 높이 {2:0.#} cm\n바닥 y=0 기준, 원점에 생성됩니다.",
                    m_WidthX * 100f, m_DepthZ * 100f, m_Height * 100f),
                MessageType.Info);

            string error = Validate();
            if (error != null)
            {
                EditorGUILayout.HelpBox(error, MessageType.Error);
            }

            EditorGUILayout.Space(4f);
            using (new EditorGUI.DisabledScope(error != null))
            {
                if (GUILayout.Button("씬에 만들기", GUILayout.Height(30f)))
                {
                    Build();
                }
            }
        }

        string Validate()
        {
            if (m_WidthX <= 0f || m_DepthZ <= 0f) return "가로와 세로는 0보다 커야 합니다.";
            if (m_TopThickness <= 0f) return "상판 두께는 0보다 커야 합니다.";
            if (m_Height <= m_TopThickness) return "높이가 상판 두께보다 커야 합니다.";
            if (m_WithLegs)
            {
                if (m_LegThickness <= 0f) return "다리 굵기는 0보다 커야 합니다.";
                if (m_LegThickness > Mathf.Min(m_WidthX, m_DepthZ)) return "다리가 상판보다 굵습니다.";
            }
            return null;
        }

        void Build()
        {
            Material mat = GetOrCreateMaterial();

            var root = new GameObject(m_Name);
            Undo.RegisterCreatedObjectUndo(root, "테이블 만들기");
            root.transform.position = Vector3.zero;

            // 상판: 윗면이 정확히 m_Height 에 오도록 중심을 내린다.
            CreateBox("Top", root.transform, mat,
                new Vector3(m_WidthX, m_TopThickness, m_DepthZ),
                new Vector3(0f, m_Height - m_TopThickness * 0.5f, 0f));

            if (m_WithLegs)
            {
                float legH = m_Height - m_TopThickness;
                float ox = m_WidthX * 0.5f - m_LegThickness * 0.5f;
                float oz = m_DepthZ * 0.5f - m_LegThickness * 0.5f;

                var corners = new[]
                {
                    new Vector2(-1f, -1f), new Vector2(1f, -1f),
                    new Vector2(-1f, 1f), new Vector2(1f, 1f)
                };

                for (int i = 0; i < corners.Length; i++)
                {
                    CreateBox("Leg" + (i + 1), root.transform, mat,
                        new Vector3(m_LegThickness, legH, m_LegThickness),
                        new Vector3(ox * corners[i].x, legH * 0.5f, oz * corners[i].y));
                }
            }

            Selection.activeGameObject = root;
            EditorGUIUtility.PingObject(root);
            Debug.Log(string.Format("[ToyFactory] '{0}' 생성: {1:0.###} x {2:0.###} m, 높이 {3:0.###} m",
                m_Name, m_WidthX, m_DepthZ, m_Height));
        }

        static void CreateBox(string name, Transform parent, Material mat, Vector3 sizeMeters, Vector3 localPos)
        {
            var go = GameObject.CreatePrimitive(PrimitiveType.Cube);
            go.name = name;
            go.transform.SetParent(parent, false);
            go.transform.localPosition = localPos;
            go.transform.localScale = sizeMeters; // Cube 가 1x1x1 이라 스케일 = 미터
            if (mat != null)
            {
                go.GetComponent<MeshRenderer>().sharedMaterial = mat;
            }
            GameObjectUtility.SetStaticEditorFlags(go, StaticEditorFlags.BatchingStatic);
        }

        static Material GetOrCreateMaterial()
        {
            var existing = AssetDatabase.LoadAssetAtPath<Material>(k_MatPath);
            if (existing != null) return existing;

            // URP 프로젝트이므로 URP/Lit 을 먼저 찾고, 없으면 Standard 로 떨어진다.
            // UnityEngine.Object 에는 ?? 를 쓰지 않는다 (== 가 오버로드되어 있어 혼동을 부른다).
            Shader shader = Shader.Find("Universal Render Pipeline/Lit");
            if (shader == null)
            {
                shader = Shader.Find("Standard");
            }
            if (shader == null)
            {
                Debug.LogWarning("[ToyFactory] 셰이더를 찾지 못해 머티리얼 없이 생성합니다.");
                return null;
            }

            if (!AssetDatabase.IsValidFolder(k_RootFolder))
            {
                AssetDatabase.CreateFolder("Assets", "ToyFactory");
            }
            if (!AssetDatabase.IsValidFolder(k_MatFolder))
            {
                AssetDatabase.CreateFolder(k_RootFolder, "Materials");
            }

            var mat = new Material(shader) { name = "Table" };
            var color = new Color(0.78f, 0.74f, 0.68f);
            if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", color);
            if (mat.HasProperty("_Color")) mat.SetColor("_Color", color);

            AssetDatabase.CreateAsset(mat, k_MatPath);
            AssetDatabase.SaveAssets();
            return mat;
        }
    }
}
