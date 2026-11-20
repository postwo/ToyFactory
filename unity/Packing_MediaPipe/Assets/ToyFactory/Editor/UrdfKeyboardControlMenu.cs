// URDF Importer 가 로봇에 자동으로 붙이는 키보드 조작기를 끄는 메뉴.
//
// URDF Importer 는 로봇을 들여올 때 Unity.Robotics.UrdfImporter.Control.Controller 를
// 뿌리에 붙인다. 화살표 키로 관절을 돌려 보는 데모용인데, 구 Input API
// (Input.GetKeyDown, Input.GetAxis)를 쓴다.
//
// 이 프로젝트는 Player Settings 의 Active Input Handling 이 'Input System Package'
// 하나로만 돼 있어서, 저 컴포넌트가 켜져 있으면 매 프레임 이런 예외가 쌓인다.
//
//   InvalidOperationException: You are trying to read Input using the UnityEngine.Input
//   class, but you have switched active Input handling to Input System package.
//
// 우리는 그 키보드 조작을 쓰지 않으므로 끈다. URDF 를 다시 들여오면 또 붙으니,
// 그때 이 메뉴를 한 번 더 누르면 된다.
using Unity.Robotics.UrdfImporter.Control;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace ToyFactory.EditorTools
{
    public static class UrdfKeyboardControlMenu
    {
        [MenuItem("ToyFactory/URDF 키보드 조작 끄기", false, 40)]
        static void DisableAll()
        {
            Controller[] found = Object.FindObjectsByType<Controller>(FindObjectsInactive.Include);

            if (found.Length == 0)
            {
                Debug.Log("[ToyFactory] 씬에 URDF 키보드 조작기가 없습니다.");
                return;
            }

            int turnedOff = 0;
            for (int i = 0; i < found.Length; i++)
            {
                Controller controller = found[i];
                if (controller == null || !controller.enabled) continue;

                Undo.RecordObject(controller, "URDF 키보드 조작 끄기");
                controller.enabled = false;
                EditorUtility.SetDirty(controller);
                turnedOff++;
                Debug.Log("[ToyFactory] 껐습니다: " + GetPath(controller.transform), controller);
            }

            if (turnedOff > 0)
            {
                EditorSceneManager.MarkSceneDirty(found[0].gameObject.scene);
            }
            Debug.Log(string.Format(
                "[ToyFactory] URDF 키보드 조작기 {0}개 중 {1}개를 껐습니다. " +
                "구 Input API 예외가 더 쌓이지 않습니다.", found.Length, turnedOff));
        }

        [MenuItem("ToyFactory/URDF 키보드 조작 끄기", true)]
        static bool DisableAllValidate()
        {
            return !Application.isPlaying;
        }

        static string GetPath(Transform target)
        {
            string path = target.name;
            Transform parent = target.parent;
            while (parent != null)
            {
                path = parent.name + "/" + path;
                parent = parent.parent;
            }
            return path;
        }
    }
}
