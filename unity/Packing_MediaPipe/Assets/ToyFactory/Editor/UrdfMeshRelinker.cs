// URDF Importer 는 임포트 도중에 STL 을 메시 에셋과 프리팹으로 만든다.
// 그 프리팹을 같은 프레임에 인스턴스화하면 메시가 아직 AssetDatabase 에 올라오기 전이라
// MeshFilter.sharedMesh 가 null 인 채로 씬에 들어간다. 에셋 파일 자체는 멀쩡하다.
// 여기서는 폴더를 강제로 다시 임포트한 뒤, 이름으로 메시를 찾아 직접 연결한다.
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace ToyFactory.EditorTools
{
    public static class UrdfMeshRelinker
    {
        const string k_UrdfFolder = "Assets/ToyFactory/URDF";

        [MenuItem("ToyFactory/URDF 메시 다시 연결", false, 22)]
        public static void Relink()
        {
            if (!AssetDatabase.IsValidFolder(k_UrdfFolder))
            {
                EditorUtility.DisplayDialog("URDF 메시 다시 연결",
                    k_UrdfFolder + " 폴더가 없습니다.", "확인");
                return;
            }

            // 1) 폴더를 강제로 다시 임포트해서 메시 에셋을 AssetDatabase 에 확실히 올린다.
            AssetDatabase.ImportAsset(k_UrdfFolder,
                ImportAssetOptions.ImportRecursive | ImportAssetOptions.ForceUpdate);
            AssetDatabase.Refresh();

            // 2) 이름 -> 메시 사전을 만든다. 파일 이름과 메시 이름 둘 다 키로 넣는다.
            var byName = new Dictionary<string, Mesh>();
            foreach (string guid in AssetDatabase.FindAssets("t:Mesh", new[] { k_UrdfFolder }))
            {
                string path = AssetDatabase.GUIDToAssetPath(guid);
                foreach (Object o in AssetDatabase.LoadAllAssetsAtPath(path))
                {
                    var m = o as Mesh;
                    if (m != null)
                    {
                        byName[m.name] = m;
                        byName[Path.GetFileNameWithoutExtension(path)] = m;
                    }
                }
            }

            var log = new StringBuilder();
            log.AppendLine("찾은 메시 " + byName.Count + "개 (키 기준)");

            // 3) 열려 있는 씬에서 비어 있는 MeshFilter 를 채운다.
            int fixedCount = 0, stillNull = 0, noFilter = 0;
            var dirty = new HashSet<Scene>();

            for (int s = 0; s < SceneManager.sceneCount; s++)
            {
                Scene scene = SceneManager.GetSceneAt(s);
                if (!scene.isLoaded) continue;

                foreach (GameObject root in scene.GetRootGameObjects())
                {
                    foreach (var r in root.GetComponentsInChildren<MeshRenderer>(true))
                    {
                        var mf = r.GetComponent<MeshFilter>();
                        if (mf == null) { noFilter++; continue; }
                        if (mf.sharedMesh != null) continue;

                        Mesh found;
                        if (!byName.TryGetValue(r.gameObject.name, out found))
                        {
                            // base_link_0 -> base_link 처럼 접미사를 떼고 한 번 더 찾는다.
                            string n = r.gameObject.name;
                            int us = n.LastIndexOf('_');
                            if (us > 0) byName.TryGetValue(n.Substring(0, us), out found);
                        }

                        if (found != null)
                        {
                            Undo.RecordObject(mf, "메시 다시 연결");
                            mf.sharedMesh = found;
                            EditorUtility.SetDirty(mf);
                            dirty.Add(scene);
                            fixedCount++;
                            log.AppendLine("  연결: " + r.gameObject.name + " <- " + found.name +
                                           " (verts=" + found.vertexCount + ")");
                        }
                        else
                        {
                            stillNull++;
                            log.AppendLine("  실패: " + r.gameObject.name + " 에 맞는 메시를 못 찾음");
                        }
                    }
                }
            }

            foreach (Scene scene in dirty) EditorSceneManager.MarkSceneDirty(scene);

            string msg = string.Format(
                "다시 연결한 메시: {0}개\n아직 비어 있는 것: {1}개\nMeshFilter 없는 렌더러: {2}개\n\n" +
                "씬 저장(Ctrl+S)을 잊지 마세요.", fixedCount, stillNull, noFilter);

            Debug.Log("[ToyFactory] URDF 메시 다시 연결\n" + log + "\n" + msg);
            EditorUtility.DisplayDialog("URDF 메시 다시 연결", msg, "확인");
        }
    }
}
