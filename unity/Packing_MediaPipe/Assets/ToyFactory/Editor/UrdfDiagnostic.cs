// fr5v6(또는 선택한 오브젝트)의 실제 렌더링 상태를 파일로 덤프한다.
// 결과는 프로젝트 폴더(Assets 바깥)의 urdf_report.txt 에 쓴다.
// 덤프가 끝나면 씬 뷰 카메라를 로봇에 맞춘다.
using System.Text;
using System.IO;
using UnityEditor;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace ToyFactory.EditorTools
{
    public static class UrdfDiagnostic
    {
        [MenuItem("ToyFactory/로봇 진단 리포트 만들기", false, 21)]
        public static void Run()
        {
            GameObject target = Selection.activeGameObject;
            if (target == null) target = Find("fr5v6");
            if (target == null)
            {
                EditorUtility.DisplayDialog("로봇 진단",
                    "fr5v6 을 찾지 못했습니다.\nHierarchy 에서 대상을 선택한 뒤 다시 실행하세요.", "확인");
                return;
            }

            var sb = new StringBuilder();
            sb.AppendLine("# 로봇 진단 리포트");
            sb.AppendLine("생성 시각: " + System.DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
            sb.AppendLine("Unity: " + Application.unityVersion);
            sb.AppendLine("렌더 파이프라인: " +
                (UnityEngine.Rendering.GraphicsSettings.currentRenderPipeline != null
                    ? UnityEngine.Rendering.GraphicsSettings.currentRenderPipeline.GetType().Name
                    : "Built-in (URP 아님!)"));
            sb.AppendLine();

            sb.AppendLine("## 대상");
            sb.AppendLine("이름: " + target.name);
            sb.AppendLine("activeInHierarchy: " + target.activeInHierarchy);
            sb.AppendLine("layer: " + target.layer + " (" + LayerMask.LayerToName(target.layer) + ")");
            sb.AppendLine("world pos: " + target.transform.position.ToString("F4"));
            sb.AppendLine("lossyScale: " + target.transform.lossyScale.ToString("F4"));
            sb.AppendLine();

            var renderers = target.GetComponentsInChildren<Renderer>(true);
            sb.AppendLine("## 렌더러 " + renderers.Length + "개");
            sb.AppendLine();

            bool any = false;
            Bounds total = new Bounds();

            foreach (var r in renderers)
            {
                var mf = r.GetComponent<MeshFilter>();
                Mesh mesh = mf != null ? mf.sharedMesh : null;
                Material mat = r.sharedMaterial;

                sb.AppendLine("- " + Path(r.transform));
                sb.AppendLine("    activeInHierarchy = " + r.gameObject.activeInHierarchy +
                              " / renderer.enabled = " + r.enabled);
                sb.AppendLine("    layer = " + r.gameObject.layer +
                              " / lossyScale = " + r.transform.lossyScale.ToString("F4"));
                sb.AppendLine("    MeshFilter = " + (mf == null ? "<<< 컴포넌트 없음 >>>" : "있음"));
                sb.AppendLine("    mesh = " + (mesh == null ? "<<< sharedMesh 가 NULL >>>"
                              : mesh.name + " verts=" + mesh.vertexCount + " subMesh=" + mesh.subMeshCount));
                sb.AppendLine("    material = " + (mat == null ? "<<< NULL >>>"
                              : mat.name + " / shader=" + (mat.shader == null ? "NULL" : mat.shader.name)));
                if (mat != null && mat.HasProperty("_BaseColor"))
                {
                    sb.AppendLine("    baseColor = " + mat.GetColor("_BaseColor"));
                }
                sb.AppendLine("    bounds center=" + r.bounds.center.ToString("F4") +
                              " size=" + r.bounds.size.ToString("F4"));

                bool drawable = r.gameObject.activeInHierarchy && r.enabled && mesh != null && mat != null;
                sb.AppendLine("    => 그려질 수 있나: " + (drawable ? "예" : "아니오"));
                sb.AppendLine();

                if (drawable && mesh.vertexCount > 0)
                {
                    if (!any) { total = r.bounds; any = true; }
                    else total.Encapsulate(r.bounds);
                }
            }

            sb.AppendLine("## 합친 경계");
            if (any)
            {
                sb.AppendLine("center = " + total.center.ToString("F4"));
                sb.AppendLine("size   = " + total.size.ToString("F4"));
                sb.AppendLine("min    = " + total.min.ToString("F4"));
                sb.AppendLine("max    = " + total.max.ToString("F4"));
            }
            else
            {
                sb.AppendLine("<<< 그려질 수 있는 렌더러가 하나도 없음 >>>");
            }
            sb.AppendLine();

            sb.AppendLine("## 씬의 루트 오브젝트");
            Scene sc = SceneManager.GetActiveScene();
            sb.AppendLine("씬: " + sc.name + " (path=" + sc.path + ", dirty=" + sc.isDirty + ")");
            foreach (var root in sc.GetRootGameObjects())
            {
                sb.AppendLine("- " + root.name + " active=" + root.activeSelf +
                              " pos=" + root.transform.position.ToString("F3") +
                              " scale=" + root.transform.localScale.ToString("F3"));
            }
            sb.AppendLine();

            Camera cam = Camera.main;
            sb.AppendLine("## Main Camera");
            if (cam != null)
            {
                sb.AppendLine("pos=" + cam.transform.position.ToString("F3") +
                              " forward=" + cam.transform.forward.ToString("F3"));
                sb.AppendLine("near=" + cam.nearClipPlane + " far=" + cam.farClipPlane +
                              " fov=" + cam.fieldOfView);
                sb.AppendLine("cullingMask=" + cam.cullingMask);
                if (any)
                {
                    var planes = GeometryUtility.CalculateFrustumPlanes(cam);
                    sb.AppendLine("로봇이 Main Camera 시야 안인가: " +
                                  GeometryUtility.TestPlanesAABB(planes, total));
                    sb.AppendLine("카메라~로봇 거리: " +
                                  Vector3.Distance(cam.transform.position, total.center).ToString("F3") + " m");
                }
            }
            else
            {
                sb.AppendLine("Main Camera 없음 (MainCamera 태그 확인)");
            }

            string outPath = Path2.Combine(Application.dataPath, "..", "urdf_report.txt");
            outPath = Path2.GetFullPath(outPath);
            File.WriteAllText(outPath, sb.ToString(), Encoding.UTF8);

            Debug.Log("[ToyFactory] 진단 리포트: " + outPath + "\n렌더러 " + renderers.Length +
                      "개, 그릴 수 있는 것 " + (any ? "있음" : "없음"));

            // 씬 뷰를 로봇에 맞춘다
            if (any && SceneView.lastActiveSceneView != null)
            {
                SceneView.lastActiveSceneView.Frame(total, false);
                SceneView.lastActiveSceneView.Repaint();
            }

            EditorUtility.DisplayDialog("로봇 진단",
                "리포트를 만들었습니다.\n\n" + outPath +
                "\n\n렌더러 " + renderers.Length + "개 / 그릴 수 있는 것: " + (any ? "있음" : "없음"), "확인");
        }

        static GameObject Find(string name)
        {
            foreach (var root in SceneManager.GetActiveScene().GetRootGameObjects())
            {
                var t = FindIn(root.transform, name);
                if (t != null) return t.gameObject;
            }
            return null;
        }

        static Transform FindIn(Transform t, string name)
        {
            if (t.name == name) return t;
            for (int i = 0; i < t.childCount; i++)
            {
                var r = FindIn(t.GetChild(i), name);
                if (r != null) return r;
            }
            return null;
        }

        static string Path(Transform t)
        {
            string p = t.name;
            while (t.parent != null) { t = t.parent; p = t.name + "/" + p; }
            return p;
        }
    }

    // System.IO.Path 가 위 Path 메서드와 이름이 겹쳐서 별칭을 쓴다.
    internal static class Path2
    {
        public static string Combine(params string[] parts) { return System.IO.Path.Combine(parts); }
        public static string GetFullPath(string p) { return System.IO.Path.GetFullPath(p); }
    }
}
