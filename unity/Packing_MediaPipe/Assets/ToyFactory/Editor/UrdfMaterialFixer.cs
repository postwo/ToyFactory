// URDF Importer 가 만든 머티리얼은 빌트인 Standard 셰이더를 쓴다.
// 이 프로젝트는 URP 라서 Standard 머티리얼은 분홍색으로 보이거나 아예 그려지지 않는다.
// 또 StlAssetPostProcessor 가 만든 프리팹은 MeshRenderer 의 머티리얼 슬롯이 비어 있어
// (m_Materials: - {fileID: 0}) 아무것도 그리지 않는다.
// 이 두 가지를 한 번에 정리한다.
using System.Collections.Generic;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace ToyFactory.EditorTools
{
    public static class UrdfMaterialFixer
    {
        const string k_SearchFolder = "Assets/ToyFactory/URDF";
        const string k_UrpLit = "Universal Render Pipeline/Lit";

        [MenuItem("ToyFactory/URDF 머티리얼 URP 로 고치기", false, 20)]
        public static void Fix()
        {
            Shader urpLit = Shader.Find(k_UrpLit);
            if (urpLit == null)
            {
                EditorUtility.DisplayDialog("URDF 머티리얼 고치기",
                    "URP Lit 셰이더를 찾지 못했습니다.\nURP 프로젝트가 맞는지 확인하세요.", "확인");
                return;
            }

            if (!AssetDatabase.IsValidFolder(k_SearchFolder))
            {
                EditorUtility.DisplayDialog("URDF 머티리얼 고치기",
                    k_SearchFolder + " 폴더가 없습니다.", "확인");
                return;
            }

            int converted = ConvertMaterials(urpLit, out Material fallback);
            int assigned = AssignMissingMaterials(fallback);

            AssetDatabase.SaveAssets();

            string msg = string.Format(
                "셰이더를 URP Lit 으로 바꾼 머티리얼: {0}개\n" +
                "비어 있던 머티리얼 슬롯을 채운 렌더러: {1}개\n\n" +
                "씬 저장(Ctrl+S)을 잊지 마세요.", converted, assigned);
            Debug.Log("[ToyFactory] " + msg.Replace("\n\n", " / ").Replace("\n", " / "));
            EditorUtility.DisplayDialog("URDF 머티리얼 고치기", msg, "확인");
        }

        /// URDF 폴더 안의 머티리얼 중 URP 가 아닌 것을 URP Lit 으로 바꾼다. 색은 유지한다.
        static int ConvertMaterials(Shader urpLit, out Material fallback)
        {
            fallback = null;
            int count = 0;

            string[] guids = AssetDatabase.FindAssets("t:Material", new[] { k_SearchFolder });
            foreach (string guid in guids)
            {
                string path = AssetDatabase.GUIDToAssetPath(guid);
                var mat = AssetDatabase.LoadAssetAtPath<Material>(path);
                if (mat == null) continue;

                if (fallback == null) fallback = mat;

                if (mat.shader != null && mat.shader.name.StartsWith("Universal Render Pipeline"))
                {
                    continue; // 이미 URP
                }

                // 바꾸기 전에 색을 빼 둔다 (Standard 는 _Color, URP 는 _BaseColor).
                Color color = Color.white;
                if (mat.HasProperty("_Color")) color = mat.GetColor("_Color");
                else if (mat.HasProperty("_BaseColor")) color = mat.GetColor("_BaseColor");

                Undo.RecordObject(mat, "URDF 머티리얼 URP 변환");
                mat.shader = urpLit;
                if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", color);
                if (mat.HasProperty("_Color")) mat.SetColor("_Color", color);

                EditorUtility.SetDirty(mat);
                count++;
            }

            return count;
        }

        /// 열려 있는 씬에서 머티리얼이 비어 있는 MeshRenderer 를 찾아 채운다.
        static int AssignMissingMaterials(Material fallback)
        {
            if (fallback == null) return 0;

            int count = 0;
            var touchedScenes = new HashSet<Scene>();

            for (int s = 0; s < SceneManager.sceneCount; s++)
            {
                Scene scene = SceneManager.GetSceneAt(s);
                if (!scene.isLoaded) continue;

                foreach (GameObject root in scene.GetRootGameObjects())
                {
                    foreach (var r in root.GetComponentsInChildren<MeshRenderer>(true))
                    {
                        Material[] mats = r.sharedMaterials;
                        bool changed = false;

                        if (mats == null || mats.Length == 0)
                        {
                            mats = new[] { fallback };
                            changed = true;
                        }
                        else
                        {
                            for (int i = 0; i < mats.Length; i++)
                            {
                                if (mats[i] == null)
                                {
                                    mats[i] = fallback;
                                    changed = true;
                                }
                            }
                        }

                        if (changed)
                        {
                            Undo.RecordObject(r, "머티리얼 채우기");
                            r.sharedMaterials = mats;
                            EditorUtility.SetDirty(r);
                            touchedScenes.Add(scene);
                            count++;
                        }
                    }
                }
            }

            foreach (Scene scene in touchedScenes)
            {
                EditorSceneManager.MarkSceneDirty(scene);
            }

            return count;
        }
    }
}
