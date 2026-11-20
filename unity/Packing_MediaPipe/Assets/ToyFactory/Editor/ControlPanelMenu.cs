// 관제 화면을 씬에 올리는 에디터 메뉴.
//
// 화면 자체는 ControlPanel 이 코드로 다 만들기 때문에 UXML·USS 자산이 없다.
// 여기서 챙길 것은 UIDocument 가 요구하는 PanelSettings 하나뿐이다.
// 씬 파일 충돌을 줄이려고 프리팹으로도 저장해 둔다 (CONVENTIONS 8.2).
using ToyFactory.Control;
using UnityEditor;
using UnityEngine;
using UnityEngine.UIElements;

namespace ToyFactory.EditorTools
{
    public static class ControlPanelMenu
    {
        const string k_RootFolder = "Assets/ToyFactory";
        const string k_UiFolder = k_RootFolder + "/UI";
        const string k_SettingsPath = k_UiFolder + "/ControlPanelSettings.asset";
        const string k_PrefabPath = k_UiFolder + "/ControlPanel.prefab";
        const string k_ObjectName = "ControlPanel";

        [MenuItem("ToyFactory/관제 화면 올리기", false, 30)]
        static void Create()
        {
            var existing = Object.FindAnyObjectByType<ControlPanel>();
            if (existing != null)
            {
                Debug.Log("[ToyFactory] 씬에 관제 화면이 이미 있습니다.");
                Selection.activeGameObject = existing.gameObject;
                EditorGUIUtility.PingObject(existing);
                return;
            }

            PanelSettings settings = FindOrCreateSettings();

            var go = new GameObject(k_ObjectName);
            Undo.RegisterCreatedObjectUndo(go, "관제 화면 올리기");

            var document = Undo.AddComponent<UIDocument>(go);
            if (settings != null)
            {
                document.panelSettings = settings;
            }
            Undo.AddComponent<ControlPanel>(go);

            SaveAsPrefab(go);

            Selection.activeGameObject = go;
            EditorGUIUtility.PingObject(go);
            Debug.Log(settings != null
                ? "[ToyFactory] 관제 화면을 올렸습니다. 재생하면 시연 데이터로 채워집니다."
                : "[ToyFactory] 관제 화면을 올렸지만 PanelSettings 가 없습니다. " +
                  "Project 창에서 Create → UI Toolkit → Panel Settings Asset 으로 하나 만들어 " +
                  "UIDocument 에 넣어 주세요.");
        }

        static PanelSettings FindOrCreateSettings()
        {
            var existing = AssetDatabase.LoadAssetAtPath<PanelSettings>(k_SettingsPath);
            if (existing != null) return existing;

            // 프로젝트에 이미 쓰던 PanelSettings 가 있으면 그걸 쓴다.
            string[] found = AssetDatabase.FindAssets("t:PanelSettings");
            if (found.Length > 0)
            {
                string path = AssetDatabase.GUIDToAssetPath(found[0]);
                var reused = AssetDatabase.LoadAssetAtPath<PanelSettings>(path);
                if (reused != null)
                {
                    Debug.Log("[ToyFactory] 기존 PanelSettings 를 씁니다: " + path);
                    return reused;
                }
            }

            ThemeStyleSheet theme = FindTheme();
            if (theme == null)
            {
                // 테마 없이 만든 PanelSettings 는 화면이 비어 보이므로 만들지 않는다.
                return null;
            }

            EnsureFolder(k_RootFolder, "Assets", "ToyFactory");
            EnsureFolder(k_UiFolder, k_RootFolder, "UI");

            var settings = ScriptableObject.CreateInstance<PanelSettings>();
            settings.themeStyleSheet = theme;
            AssetDatabase.CreateAsset(settings, k_SettingsPath);
            AssetDatabase.SaveAssets();
            Debug.Log("[ToyFactory] PanelSettings 를 만들었습니다: " + k_SettingsPath);
            return settings;
        }

        static ThemeStyleSheet FindTheme()
        {
            string[] found = AssetDatabase.FindAssets("t:ThemeStyleSheet", new[] { "Assets", "Packages" });
            for (int i = 0; i < found.Length; i++)
            {
                string path = AssetDatabase.GUIDToAssetPath(found[i]);
                var theme = AssetDatabase.LoadAssetAtPath<ThemeStyleSheet>(path);
                if (theme != null) return theme;
            }
            Debug.LogWarning("[ToyFactory] 런타임 테마(ThemeStyleSheet)를 찾지 못했습니다. " +
                "Project 창에서 Create → UI Toolkit → Panel Settings Asset 을 한 번 만들면 테마도 같이 생깁니다.");
            return null;
        }

        static void SaveAsPrefab(GameObject go)
        {
            if (!AssetDatabase.IsValidFolder(k_UiFolder)) return;
            if (AssetDatabase.LoadAssetAtPath<GameObject>(k_PrefabPath) != null) return;
            PrefabUtility.SaveAsPrefabAssetAndConnect(go, k_PrefabPath, InteractionMode.UserAction);
            Debug.Log("[ToyFactory] 프리팹으로 저장했습니다: " + k_PrefabPath);
        }

        static void EnsureFolder(string folder, string parent, string name)
        {
            if (!AssetDatabase.IsValidFolder(folder))
            {
                AssetDatabase.CreateFolder(parent, name);
            }
        }
    }
}
