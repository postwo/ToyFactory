// URDF 로 들여온 로봇을 시뮬레이션에 쓸 수 있게 손보는 에디터 창.
//
// URDF Importer 가 막 들여온 로봇은 그대로 재생하면 주저앉는다. 두 가지 때문이다.
//
//   1) 뿌리 ArticulationBody 의 Immovable 이 꺼져 있고 중력이 켜져 있어서, 로봇 전체가
//      바닥에 고정되지 않고 떨어진다.
//   2) 관절 드라이브의 stiffness·damping 이 0 이라 관절이 힘을 못 내고 팔이 접힌다.
//      (Importer 가 붙이는 Control.Controller 의 stiffness·damping 기본값이 0 이다.
//       그 컴포넌트가 켜져 있어도 0 을 그대로 드라이브에 써 넣는다.)
//
// 덤으로 그 Control.Controller 는 구 Input API 를 써서, Active Input Handling 이
// Input System 전용인 이 프로젝트에서는 매 프레임 예외를 던진다. 그래서 같이 꺼 준다.
//
// LIMO 처럼 돌아다녀야 하는 로봇에는 '바닥 고정'을 끄고 적용한다.
using Unity.Robotics.UrdfImporter.Control;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace ToyFactory.EditorTools
{
    public class UrdfRobotSetupWindow : EditorWindow
    {
        [Tooltip("뿌리를 바닥에 고정한다. 팔은 켜고, LIMO 처럼 주행하는 로봇은 끈다")]
        bool m_Immovable = true;
        bool m_HoldJoints = true;
        bool m_DisableKeyboard = true;

        float m_Stiffness = 10000f;
        float m_Damping = 100f;
        float m_ForceLimit = 1000f;
        float m_JointFriction = 10f;
        float m_AngularDamping = 10f;

        [MenuItem("ToyFactory/URDF 로봇 세우기", false, 40)]
        static void Open()
        {
            var w = GetWindow<UrdfRobotSetupWindow>(true, "URDF 로봇 세우기", true);
            w.minSize = new Vector2(380f, 340f);
            w.Show();
        }

        void OnGUI()
        {
            EditorGUILayout.Space(4f);
            EditorGUILayout.HelpBox(
                "URDF 로 막 들여온 로봇은 그대로 재생하면 주저앉습니다.\n" +
                "뿌리가 바닥에 고정돼 있지 않고, 관절 드라이브가 0 이기 때문입니다.",
                MessageType.Info);

            EditorGUILayout.Space(4f);
            m_Immovable = EditorGUILayout.Toggle("뿌리를 바닥에 고정", m_Immovable);
            if (!m_Immovable)
            {
                EditorGUILayout.HelpBox("LIMO 처럼 주행하는 로봇은 이게 꺼져 있어야 합니다.", MessageType.None);
            }

            m_HoldJoints = EditorGUILayout.Toggle("관절 잡아 주기", m_HoldJoints);
            using (new EditorGUI.DisabledScope(!m_HoldJoints))
            {
                EditorGUI.indentLevel++;
                m_Stiffness = EditorGUILayout.FloatField("stiffness", m_Stiffness);
                m_Damping = EditorGUILayout.FloatField("damping", m_Damping);
                m_ForceLimit = EditorGUILayout.FloatField("force limit", m_ForceLimit);
                m_JointFriction = EditorGUILayout.FloatField("관절 마찰", m_JointFriction);
                m_AngularDamping = EditorGUILayout.FloatField("각 감쇠", m_AngularDamping);
                EditorGUI.indentLevel--;
            }

            m_DisableKeyboard = EditorGUILayout.Toggle("키보드 조작기 끄기", m_DisableKeyboard);
            if (m_DisableKeyboard)
            {
                EditorGUILayout.HelpBox(
                    "Importer 가 붙이는 Control.Controller 는 구 Input API 를 써서,\n" +
                    "이 프로젝트(Input System 전용)에서는 매 프레임 예외를 냅니다.",
                    MessageType.None);
            }

            EditorGUILayout.Space(6f);
            GameObject selected = Selection.activeGameObject;
            using (new EditorGUI.DisabledScope(selected == null))
            {
                string label = selected == null ? "선택한 로봇에 적용" : "'" + selected.name + "' 에 적용";
                if (GUILayout.Button(label, GUILayout.Height(28f)))
                {
                    Apply(selected.GetComponentsInChildren<ArticulationBody>(true),
                        selected.GetComponentsInChildren<Controller>(true), selected.name);
                }
            }

            EditorGUILayout.Space(2f);
            if (GUILayout.Button("씬 전체에 적용", GUILayout.Height(24f)))
            {
                Apply(Object.FindObjectsByType<ArticulationBody>(FindObjectsInactive.Include),
                    Object.FindObjectsByType<Controller>(FindObjectsInactive.Include), "씬 전체");
            }

            if (Application.isPlaying)
            {
                EditorGUILayout.Space(4f);
                EditorGUILayout.HelpBox("재생 중에 바꾼 값은 저장되지 않습니다. 멈춘 뒤에 적용하세요.", MessageType.Warning);
            }
        }

        void Apply(ArticulationBody[] bodies, Controller[] controllers, string what)
        {
            if (bodies.Length == 0)
            {
                Debug.LogWarning("[ToyFactory] " + what + " 에서 ArticulationBody 를 찾지 못했습니다. " +
                    "URDF 로 들여온 로봇을 고르세요.");
                return;
            }

            int roots = 0;
            int joints = 0;
            MarkDirty();

            for (int i = 0; i < bodies.Length; i++)
            {
                ArticulationBody body = bodies[i];
                if (body == null) continue;
                Undo.RecordObject(body, "URDF 로봇 세우기");

                if (body.isRoot)
                {
                    body.immovable = m_Immovable;
                    roots++;
                }
                else if (m_HoldJoints && body.jointType != ArticulationJointType.FixedJoint)
                {
                    body.jointFriction = m_JointFriction;
                    body.angularDamping = m_AngularDamping;

                    ArticulationDrive drive = body.xDrive;
                    drive.stiffness = m_Stiffness;
                    drive.damping = m_Damping;
                    drive.forceLimit = m_ForceLimit;
                    body.xDrive = drive;
                    joints++;
                }
                EditorUtility.SetDirty(body);
            }

            int keyboard = 0;
            if (m_DisableKeyboard)
            {
                for (int i = 0; i < controllers.Length; i++)
                {
                    Controller controller = controllers[i];
                    if (controller == null || !controller.enabled) continue;
                    Undo.RecordObject(controller, "URDF 로봇 세우기");
                    controller.enabled = false;
                    EditorUtility.SetDirty(controller);
                    keyboard++;
                }
            }

            Debug.Log(string.Format(
                "[ToyFactory] {0}: 뿌리 {1}개 바닥 고정 {2}, 관절 {3}개 잡음(stiffness {4:0}), 키보드 조작기 {5}개 끔",
                what, roots, m_Immovable ? "켬" : "끔", joints, m_Stiffness, keyboard));
        }

        static void MarkDirty()
        {
            if (!Application.isPlaying)
            {
                EditorSceneManager.MarkSceneDirty(
                    UnityEngine.SceneManagement.SceneManager.GetActiveScene());
            }
        }
    }
}
