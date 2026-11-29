// 씬의 조명과 색을 실물 작업장(2026-11-29 저녁 사진)에 가깝게 맞춘다. 여러 번 실행해도 결과가 같다.
// 메뉴: ToyFactory → 실물 작업장처럼 보이게 맞추기. 실행 뒤 씬까지 저장한다.
using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace ToyFactory.EditorTools
{
    public static class RealLookMenu
    {
        const string k_Scene = "Assets/Scenes/ToyFactory.unity";
        const string k_Folder = "Assets/ToyFactory/Materials/RealLook";
        const string k_RoomName = "RealRoom";

        static readonly Color k_Table = new Color(0.92f, 0.925f, 0.93f);
        static readonly Color k_Wall = new Color(0.93f, 0.94f, 0.925f);
        static readonly Color k_Floor = new Color(0.64f, 0.64f, 0.62f);
        static readonly Color k_Aluminium = new Color(0.68f, 0.70f, 0.70f);
        static readonly Color k_RobotPaint = new Color(0.90f, 0.895f, 0.87f);
        static readonly Color k_Cardboard = new Color(0.66f, 0.54f, 0.36f);
        static readonly Color k_Tape = new Color(0.95f, 0.79f, 0.08f);
        static readonly Color k_Background = new Color(0.80f, 0.81f, 0.80f);

        [MenuItem("ToyFactory/실물 작업장처럼 보이게 맞추기")]
        public static void Apply()
        {
            var scene = EditorSceneManager.GetActiveScene().path == k_Scene
                ? EditorSceneManager.GetActiveScene()
                : EditorSceneManager.OpenScene(k_Scene);
            Directory.CreateDirectory(k_Folder);
            AssetDatabase.Refresh();

            ApplyLighting();
            ApplyMaterials();
            ApplyRoom();
            ApplyPostProcessing();

            EditorSceneManager.MarkSceneDirty(scene);
            EditorSceneManager.SaveScene(scene);
            AssetDatabase.SaveAssets();
            Debug.Log("[ToyFactory] 조명과 색을 실물 작업장에 맞췄습니다.");
        }

        // 형광등 실내: 사방에서 고르게 밝고 그림자는 옅다.
        static void ApplyLighting()
        {
            RenderSettings.ambientMode = AmbientMode.Flat;
            RenderSettings.ambientLight = new Color(0.80f, 0.81f, 0.82f);
            RenderSettings.reflectionIntensity = 0.45f;

            var sun = Require("Directional Light").GetComponent<Light>();
            sun.useColorTemperature = true;
            sun.colorTemperature = 5800f;
            sun.color = Color.white;
            sun.intensity = 0.75f;
            sun.shadows = LightShadows.Soft;
            sun.shadowStrength = 0.35f;
            sun.transform.rotation = Quaternion.Euler(68f, -25f, 0f);
            EditorUtility.SetDirty(sun);
        }

        static void ApplyMaterials()
        {
            Paint(Load("Assets/Material/Table.mat"), k_Table, 0f, 0.3f);
            Paint(Load("Assets/Material/Line.mat"), k_Tape, 0f, 0.35f);
            Paint(Load("Assets/ToyFactory/URDF/fr5/Materials/rgba-0.89804-0.91765-0.92941-1.mat"), k_RobotPaint, 0f, 0.5f);

            Material floor = Load("Assets/ToyFactory/Materials/FactoryFloor.mat");
            Paint(floor, k_Floor, 0f, 0.35f);
            floor.SetTexture("_BaseMap", Speckle());
            floor.SetTextureScale("_BaseMap", new Vector2(6f, 6f));

            Assign(Require("RobotStand"), Create("StandAluminium", k_Aluminium, 0.55f, 0.45f));

            Transform tray = Require("KittingPlace").transform;
            Material white = Create("TrayWhite", k_Table, 0f, 0.35f);
            foreach (string wall in new[] { "LeftWall", "RightWall", "FrontWall", "BackWall" })
                Assign(tray.Find(wall).gameObject, white);

            Transform bottom = tray.Find("TrayBottom");
            if (bottom == null)
            {
                var cube = GameObject.CreatePrimitive(PrimitiveType.Cube);
                // 보이기만 하는 바닥이다. 충돌체가 있으면 블록 물리가 달라진다.
                Object.DestroyImmediate(cube.GetComponent<Collider>());
                cube.name = "TrayBottom";
                bottom = cube.transform;
                bottom.SetParent(tray, false);
            }
            bottom.localPosition = new Vector3(0f, 0.0025f, 0f);
            bottom.localScale = new Vector3(0.279f, 0.001f, 0.344f);
            Assign(bottom.gameObject, Create("Cardboard", k_Cardboard, 0f, 0.1f));
        }

        // 공장 배경 대신 라인 뒤의 흰 벽. 벽은 앞면만 보여 카메라가 뒤로 돌아가도 가리지 않는다.
        static void ApplyRoom()
        {
            GameObject hall = GameObject.Find("FactoryHall");
            if (hall != null) hall.SetActive(false);

            Bounds track = BoundsOf(renderer => renderer.name.EndsWith("Line"));
            Bounds tables = BoundsOf(renderer => renderer.sharedMaterial != null && renderer.sharedMaterial.name == "Table");
            Vector3 stand = Require("RobotStand").transform.position;

            bool alongX = track.size.x > track.size.z;
            Vector3 across = alongX ? Vector3.forward : Vector3.right;
            float side = Mathf.Sign(Vector3.Dot(track.center - stand, across));
            float edge = side > 0f ? Vector3.Dot(tables.max, across) : Vector3.Dot(tables.min, across);

            GameObject room = GameObject.Find(k_RoomName) ?? new GameObject(k_RoomName);
            Transform wall = room.transform.Find("Wall");
            if (wall == null)
            {
                var quad = GameObject.CreatePrimitive(PrimitiveType.Quad);
                Object.DestroyImmediate(quad.GetComponent<Collider>());
                quad.name = "Wall";
                wall = quad.transform;
                wall.SetParent(room.transform, false);
            }
            Vector3 centre = alongX
                ? new Vector3(track.center.x, 1.3f, edge + side * 0.03f)
                : new Vector3(edge + side * 0.03f, 1.3f, track.center.z);
            wall.position = centre;
            // Quad 의 보이는 면은 -forward 쪽이다.
            wall.rotation = Quaternion.LookRotation(across * side, Vector3.up);
            wall.localScale = new Vector3(8f, 2.6f, 1f);
            Material paint = Create("WallPaint", k_Wall, 0f, 0.1f);
            Assign(wall.gameObject, paint);
            wall.GetComponent<MeshRenderer>().shadowCastingMode = ShadowCastingMode.Off;

            // 로봇 카메라(손목·LIMO)는 인식에 쓰이므로 배경 설정을 바꾸지 않는다.
            foreach (string name in new[] { "Main Camera", "OverviewCamera" })
            {
                var camera = Require(name).GetComponent<Camera>();
                camera.clearFlags = CameraClearFlags.SolidColor;
                camera.backgroundColor = k_Background;
                EditorUtility.SetDirty(camera);
            }
        }

        static void ApplyPostProcessing()
        {
            var profile = AssetDatabase.LoadAssetAtPath<VolumeProfile>("Assets/Settings/SampleSceneProfile.asset");
            if (profile.TryGet(out Vignette vignette)) vignette.intensity.Override(0f);
            if (profile.TryGet(out Bloom bloom)) bloom.intensity.Override(0f);
            if (profile.TryGet(out Tonemapping tonemapping)) tonemapping.mode.Override(TonemappingMode.Neutral);
            EditorUtility.SetDirty(profile);
        }

        /// <summary>흰 바탕에 작은 점이 박힌 바닥 타일 무늬. 같은 씨앗이라 늘 같은 그림이다.</summary>
        static Texture2D Speckle()
        {
            const string path = k_Folder + "/FloorSpeckle.png";
            if (!File.Exists(path))
            {
                const int size = 512;
                var random = new System.Random(7);
                var image = new Texture2D(size, size, TextureFormat.RGB24, false);
                for (int y = 0; y < size; y++)
                {
                    for (int x = 0; x < size; x++)
                    {
                        float value = 0.96f + (float)random.NextDouble() * 0.04f;
                        if (random.NextDouble() < 0.025) value = 0.7f + (float)random.NextDouble() * 0.15f;
                        if (x < 2 || y < 2) value = 0.8f;
                        image.SetPixel(x, y, new Color(value, value, value));
                    }
                }
                File.WriteAllBytes(path, image.EncodeToPNG());
                Object.DestroyImmediate(image);
                AssetDatabase.ImportAsset(path);
            }
            return AssetDatabase.LoadAssetAtPath<Texture2D>(path);
        }

        static Bounds BoundsOf(System.Func<Renderer, bool> match)
        {
            Bounds? bounds = null;
            foreach (Renderer renderer in Require("Environment").GetComponentsInChildren<Renderer>())
            {
                if (!match(renderer)) continue;
                if (bounds == null) bounds = renderer.bounds;
                else
                {
                    Bounds grown = bounds.Value;
                    grown.Encapsulate(renderer.bounds);
                    bounds = grown;
                }
            }
            return bounds ?? throw new System.InvalidOperationException("벽 위치를 정할 라인·테이블을 찾지 못했습니다");
        }

        static GameObject Require(string name)
        {
            GameObject found = GameObject.Find(name);
            return found != null ? found : throw new System.InvalidOperationException($"씬에서 '{name}' 를 찾지 못했습니다");
        }

        static Material Load(string path) => AssetDatabase.LoadAssetAtPath<Material>(path)
            ?? throw new System.InvalidOperationException($"재질이 없습니다: {path}");

        static Material Create(string name, Color color, float metallic, float smoothness)
        {
            string path = $"{k_Folder}/{name}.mat";
            var material = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (material == null)
            {
                material = new Material(Shader.Find("Universal Render Pipeline/Lit"));
                AssetDatabase.CreateAsset(material, path);
            }
            Paint(material, color, metallic, smoothness);
            return material;
        }

        static void Paint(Material material, Color color, float metallic, float smoothness)
        {
            material.SetColor("_BaseColor", color);
            material.SetFloat("_Metallic", metallic);
            material.SetFloat("_Smoothness", smoothness);
            EditorUtility.SetDirty(material);
        }

        static void Assign(GameObject target, Material material)
        {
            var renderer = target.GetComponent<Renderer>();
            renderer.sharedMaterial = material;
            EditorUtility.SetDirty(renderer);
        }
    }
}
