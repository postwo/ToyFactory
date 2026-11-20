// LIMO 를 씬에 들여오고 ROS 주행을 붙이는 에디터 창.
//
// 쓰는 길이 두 가지다.
//   1) URDF Importer 로 Assets/ToyFactory/URDF/limo/limo.urdf 를 불러온 뒤
//      그 로봇을 고르고 "선택한 LIMO 에 ROS 붙이기" 를 누른다 (계획안 7장이 정한 길).
//   2) 아직 URDF 를 안 불러왔으면 "기본 도형으로 LIMO 만들기" 를 눌러 같은 치수·같은
//      링크 이름의 간이 모델을 바로 만든다. 1번과 똑같이 ROS 가 붙는다.
//
// 링크 이름을 URDF 와 똑같이 두기 때문에 두 경우 모두 같은 코드로 바퀴와 카메라를 찾는다.
using ToyFactory.Robot;
using UnityEditor;
using UnityEngine;

namespace ToyFactory.EditorTools
{
    public class LimoRigWindow : EditorWindow
    {
        const string k_RootFolder = "Assets/ToyFactory";
        const string k_MatFolder = k_RootFolder + "/Materials";
        const string k_UrdfPath = k_RootFolder + "/URDF/limo/limo.urdf";

        // URDF 실측값 (미터). limo.urdf 와 같은 값을 쓴다.
        const float k_BodyLength = 0.322f;   // ROS x
        const float k_BodyWidth = 0.200f;    // ROS y
        const float k_BodyHeight = 0.090f;   // ROS z
        const float k_BodyCenterY = 0.100f;  // 바닥에서 본체 중심까지
        const float k_WheelRadius = 0.045f;
        const float k_WheelWidth = 0.045f;
        const float k_WheelBaseHalf = 0.100f;
        // 윤거 0.14 의 절반. AgileX 공식 limo_ackerman.xacro 값이다.
        const float k_TrackHalf = 0.070f;
        const float k_MaxSteerDeg = 30f;
        const float k_TrayCenterY = 0.051f;  // base_link 기준
        const float k_TrayLength = 0.240f;
        const float k_TrayWidth = 0.190f;
        const float k_TrayHeight = 0.012f;
        const float k_CameraForward = 0.155f;
        const float k_CameraUp = 0.055f;     // base_link 기준
        const float k_CameraPitchDeg = 20f;

        // 앞 둘, 뒤 둘 순서. 각 쌍은 왼쪽 먼저다.
        static readonly string[] k_WheelNames =
        {
            "front_left_wheel_link", "front_right_wheel_link",
            "rear_left_wheel_link", "rear_right_wheel_link"
        };

        const string k_LeftHinge = "left_steering_hinge";
        const string k_RightHinge = "right_steering_hinge";

        string m_Name = "Limo";
        Vector3 m_Position = Vector3.zero;
        float m_YawDeg;
        bool m_WithCameraPublisher = true;

        [MenuItem("ToyFactory/LIMO 들여오기", false, 20)]
        static void Open()
        {
            var w = GetWindow<LimoRigWindow>(true, "LIMO 들여오기", true);
            w.minSize = new Vector2(380f, 330f);
            w.Show();
        }

        void OnGUI()
        {
            EditorGUILayout.Space(4f);
            EditorGUILayout.LabelField("1. URDF 로 들여오기", EditorStyles.boldLabel);
            EditorGUILayout.HelpBox(
                "Project 창에서 " + k_UrdfPath + " 를 오른쪽 클릭 →\n" +
                "'Import Robot from Selected URDF file' 로 불러옵니다.\n" +
                "불러온 로봇을 고른 뒤 아래 버튼으로 ROS 를 붙입니다.",
                MessageType.Info);

            using (new EditorGUI.DisabledScope(Selection.activeGameObject == null))
            {
                if (GUILayout.Button("선택한 LIMO 에 ROS 붙이기", GUILayout.Height(26f)))
                {
                    AttachRos(Selection.activeGameObject);
                }
            }

            EditorGUILayout.Space(10f);
            EditorGUILayout.LabelField("2. 기본 도형으로 만들기", EditorStyles.boldLabel);
            m_Name = EditorGUILayout.TextField("이름", m_Name);
            m_Position = EditorGUILayout.Vector3Field("놓을 위치 (바닥 y=0)", m_Position);
            m_YawDeg = EditorGUILayout.FloatField("바라보는 방향 (y 회전, 도)", m_YawDeg);
            m_WithCameraPublisher = EditorGUILayout.Toggle("앞 카메라 발행 붙이기", m_WithCameraPublisher);

            EditorGUILayout.HelpBox(
                string.Format(
                    "아커만 조향 · 본체 {0:0.###} x {1:0.###} x {2:0.###} m · 바퀴 지름 {3:0.###} m\n" +
                    "축간 {4:0.##} · 윤거 {5:0.##} · 조향 한계 ±{6:0}도 → 최소 회전 반경 {7:0.00} m\n" +
                    "적재함 윗면 {8:0.###} m · 카메라 {9:0.#}도 아래",
                    k_BodyLength, k_BodyWidth, k_BodyHeight, k_WheelRadius * 2f,
                    k_WheelBaseHalf * 2f, k_TrackHalf * 2f, k_MaxSteerDeg,
                    k_WheelBaseHalf * 2f / Mathf.Tan(k_MaxSteerDeg * Mathf.Deg2Rad),
                    k_BodyCenterY + k_TrayCenterY + k_TrayHeight * 0.5f, k_CameraPitchDeg),
                MessageType.None);

            EditorGUILayout.HelpBox(
                "아커만은 제자리에서 돌지 못합니다. 배송지에서 키팅 구역으로는 돌아서지 않고 후진합니다.",
                MessageType.None);

            if (GUILayout.Button("기본 도형으로 LIMO 만들기", GUILayout.Height(30f)))
            {
                GameObject limo = BuildPrimitiveLimo();
                AttachRos(limo);
                Selection.activeGameObject = limo;
                EditorGUIUtility.PingObject(limo);
            }

            EditorGUILayout.Space(8f);
            EditorGUILayout.HelpBox(
                "ROS 연결은 Robotics → ROS Settings 에서 Protocol 을 ROS2 로 두고\n" +
                "ROS IP Address 를 PC 2 주소로 맞춥니다. 씬에는 ROSConnection 이 필요하며,\n" +
                "없으면 실행할 때 자동으로 만들어집니다.",
                MessageType.Info);
        }

        // ───── 간이 모델 만들기 ─────

        GameObject BuildPrimitiveLimo()
        {
            Material bodyMat = GetOrCreateMaterial("LimoBody", new Color(0.18f, 0.20f, 0.22f));
            Material wheelMat = GetOrCreateMaterial("LimoWheel", new Color(0.08f, 0.08f, 0.09f));
            Material trayMat = GetOrCreateMaterial("LimoTray", new Color(0.72f, 0.70f, 0.66f));

            var root = new GameObject(m_Name);
            Undo.RegisterCreatedObjectUndo(root, "LIMO 만들기");
            root.transform.SetPositionAndRotation(m_Position, Quaternion.Euler(0f, m_YawDeg, 0f));

            var footprint = new GameObject("base_footprint");
            footprint.transform.SetParent(root.transform, false);

            var baseLink = new GameObject("base_link");
            baseLink.transform.SetParent(root.transform, false);
            baseLink.transform.localPosition = new Vector3(0f, k_BodyCenterY, 0f);

            // 본체: Unity 는 x 가 오른쪽, z 가 앞이라 ROS 의 (x, y, z) 가 (z, -x, y) 가 된다.
            CreateBox("Body", baseLink.transform, bodyMat,
                new Vector3(k_BodyWidth, k_BodyHeight, k_BodyLength), Vector3.zero, true);

            // 적재함
            var cargo = new GameObject("cargo_link");
            cargo.transform.SetParent(baseLink.transform, false);
            cargo.transform.localPosition = new Vector3(0f, k_TrayCenterY, 0f);
            CreateBox("Tray", cargo.transform, trayMat,
                new Vector3(k_TrayWidth, k_TrayHeight, k_TrayLength), Vector3.zero, true);

            // 앞바퀴는 조향 힌지에 매단다. 힌지가 돌고, 그 밑에서 바퀴가 구른다.
            // 뒷바퀴는 base_link 에 바로 단다 (아커만: 뒤는 조향하지 않는다).
            float wheelY = k_WheelRadius - k_BodyCenterY;
            for (int i = 0; i < k_WheelNames.Length; i++)
            {
                bool front = i < 2;
                bool left = (i % 2) == 0;
                float x = left ? -k_TrackHalf : k_TrackHalf;
                float z = front ? k_WheelBaseHalf : -k_WheelBaseHalf;

                Transform parent = baseLink.transform;
                if (front)
                {
                    var hinge = new GameObject(left ? k_LeftHinge : k_RightHinge);
                    hinge.transform.SetParent(baseLink.transform, false);
                    hinge.transform.localPosition = new Vector3(x, wheelY, z);
                    parent = hinge.transform;
                }

                var wheel = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
                wheel.name = k_WheelNames[i];
                wheel.transform.SetParent(parent, false);
                // 힌지 밑에 달 때는 힌지가 이미 자리를 잡고 있으므로 제자리에 둔다.
                wheel.transform.localPosition = front ? Vector3.zero : new Vector3(x, wheelY, z);
                wheel.transform.localRotation = Quaternion.Euler(0f, 0f, 90f);
                // 기본 원기둥은 높이 2, 지름 1 이다.
                wheel.transform.localScale = new Vector3(k_WheelRadius * 2f, k_WheelWidth * 0.5f, k_WheelRadius * 2f);
                SetMaterial(wheel, wheelMat);
                // 바퀴 물리를 쓰지 않으므로 콜라이더는 지운다 (캡슐이라 모양도 맞지 않는다).
                Collider collider = wheel.GetComponent<Collider>();
                if (collider != null)
                {
                    DestroyImmediate(collider);
                }
            }

            // 앞 카메라
            var cameraLink = new GameObject("camera_link");
            cameraLink.transform.SetParent(baseLink.transform, false);
            cameraLink.transform.localPosition = new Vector3(0f, k_CameraUp, k_CameraForward);
            cameraLink.transform.localRotation = Quaternion.Euler(k_CameraPitchDeg, 0f, 0f);

            return root;
        }

        static void CreateBox(string name, Transform parent, Material mat, Vector3 size, Vector3 localPos, bool keepCollider)
        {
            var go = GameObject.CreatePrimitive(PrimitiveType.Cube);
            go.name = name;
            go.transform.SetParent(parent, false);
            go.transform.localPosition = localPos;
            go.transform.localScale = size; // Cube 가 1x1x1 이라 스케일 = 미터
            SetMaterial(go, mat);
            if (!keepCollider)
            {
                Collider collider = go.GetComponent<Collider>();
                if (collider != null)
                {
                    DestroyImmediate(collider);
                }
            }
        }

        static void SetMaterial(GameObject go, Material mat)
        {
            if (mat == null) return;
            var renderer = go.GetComponent<MeshRenderer>();
            if (renderer != null)
            {
                renderer.sharedMaterial = mat;
            }
        }

        // ───── ROS 붙이기 ─────

        void AttachRos(GameObject root)
        {
            if (root == null)
            {
                Debug.LogWarning("[ToyFactory] LIMO 로 쓸 오브젝트를 먼저 고르세요.");
                return;
            }

            Transform baseLink = FindByName(root.transform, "base_link");
            if (baseLink == null)
            {
                baseLink = root.transform;
                Debug.LogWarning("[ToyFactory] base_link 를 못 찾아 고른 오브젝트를 본체로 씁니다.");
            }

            var wheels = new System.Collections.Generic.List<Transform>();
            for (int i = 0; i < k_WheelNames.Length; i++)
            {
                Transform wheel = FindByName(root.transform, k_WheelNames[i]);
                if (wheel != null)
                {
                    wheels.Add(wheel);
                }
            }

            // 조향 힌지는 좌, 우 순서로 넘긴다 (LimoDriver 가 그 순서를 기대한다).
            Transform leftHinge = FindByName(root.transform, k_LeftHinge);
            Transform rightHinge = FindByName(root.transform, k_RightHinge);
            var hinges = new System.Collections.Generic.List<Transform>();
            if (leftHinge != null) hinges.Add(leftHinge);
            if (rightHinge != null) hinges.Add(rightHinge);

            LimoDriver driver = root.GetComponent<LimoDriver>();
            if (driver == null)
            {
                driver = Undo.AddComponent<LimoDriver>(root);
            }
            Undo.RecordObject(driver, "LIMO 부품 연결");
            driver.SetParts(hinges.ToArray(), wheels.ToArray());
            EditorUtility.SetDirty(driver);

            if (hinges.Count != 2)
            {
                Debug.LogWarning(string.Format(
                    "[ToyFactory] 조향 힌지를 {0}개만 찾았습니다. '{1}' · '{2}' 이름이 맞는지 확인하세요. " +
                    "힌지가 없으면 조향이 화면에 보이지 않습니다(주행 자체는 됩니다).",
                    hinges.Count, k_LeftHinge, k_RightHinge));
            }

            int cameraCount = 0;
            if (m_WithCameraPublisher)
            {
                cameraCount = AttachCamera(root);
            }

            Debug.Log(string.Format(
                "[ToyFactory] '{0}' 에 LimoDriver 를 붙였습니다. 바퀴 {1}개, 카메라 {2}개, 토픽 {3}",
                root.name, wheels.Count, cameraCount, RosTopics.CmdVel));

            if (wheels.Count != k_WheelNames.Length)
            {
                Debug.LogWarning(string.Format(
                    "[ToyFactory] 바퀴를 {0}개만 찾았습니다. 링크 이름이 limo.urdf 와 같은지 확인하세요.",
                    wheels.Count));
            }
        }

        static int AttachCamera(GameObject root)
        {
            Transform cameraLink = FindByName(root.transform, "camera_link");
            if (cameraLink == null)
            {
                Debug.LogWarning("[ToyFactory] camera_link 가 없어 카메라 발행은 건너뜁니다.");
                return 0;
            }

            var camera = cameraLink.GetComponent<Camera>();
            if (camera == null)
            {
                camera = Undo.AddComponent<Camera>(cameraLink.gameObject);
                Undo.RecordObject(camera, "LIMO 카메라 설정");
                camera.fieldOfView = 60f;
                camera.nearClipPlane = 0.02f;
                camera.farClipPlane = 20f;
                EditorUtility.SetDirty(camera);
            }

            if (cameraLink.GetComponent<LimoCameraPublisher>() == null)
            {
                Undo.AddComponent<LimoCameraPublisher>(cameraLink.gameObject);
            }
            return 1;
        }

        static Transform FindByName(Transform root, string name)
        {
            Transform[] all = root.GetComponentsInChildren<Transform>(true);
            for (int i = 0; i < all.Length; i++)
            {
                if (all[i].name == name) return all[i];
            }
            return null;
        }

        static Material GetOrCreateMaterial(string name, Color color)
        {
            string path = k_MatFolder + "/" + name + ".mat";
            var existing = AssetDatabase.LoadAssetAtPath<Material>(path);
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
                Debug.LogWarning("[ToyFactory] 셰이더를 찾지 못해 머티리얼 없이 만듭니다.");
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

            var mat = new Material(shader) { name = name };
            if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", color);
            if (mat.HasProperty("_Color")) mat.SetColor("_Color", color);

            AssetDatabase.CreateAsset(mat, path);
            AssetDatabase.SaveAssets();
            return mat;
        }
    }
}
