using System;
using System.Collections.Generic;
using UnityEditor;
using UnityEngine;

namespace ToyFactory.EditorTools
{
    public static class KittingIngredientBuilder
    {
        const string Root = "Assets/ToyFactory/Prefabs/Kitting";
        const string Geometry = Root + "/Geometry";
        const string Surface = Root + "/Materials";
        const float BoxWidth = 0.215f;
        const float BoxDepth = 0.045f;
        const float BoxHeight = 0.045f;
        const float Board = 0.003f;
        // 긴 벽과 칸막이의 바닥 윗면 위 높이. 실물은 바닥판까지 16 mm, 바닥판 5 mm 다. 더 높이면 놓으러 온 그리퍼가 뚫는다.
        const float SideWallHeight = 0.011f;
        const int SlotCount = 5;

        // 제품 사진의 W × H는 구형 재료에, W × D는 단면형 재료에 적용한다.
        // 사진에 없는 두께·질량은 실측 전 시뮬레이션 초기값이다.
        readonly struct Ingredient
        {
            public readonly string Name;
            public readonly Vector3 Size;
            public readonly float Mass;
            public readonly uint Base, Accent, Mark;
            public readonly bool Rounded;

            public Ingredient(string name, float width, float height, float depth, float grams,
                uint body, uint accent, uint mark, bool rounded = false)
            {
                Name = name;
                Size = new Vector3(width, height, depth) * 0.001f;
                Mass = grams * 0.001f;
                Base = body;
                Accent = accent;
                Mark = mark;
                Rounded = rounded;
            }
        }

        static readonly Ingredient[] Ingredients =
        {
            new Ingredient("PinkBerry",      34, 32, 34, 20, 0xEF9DB4, 0x245F3C, 0xAD3658, true),
            new Ingredient("RedBerry",       33, 32, 33, 20, 0xCC4548, 0x552C29, 0x54232C, true),
            new Ingredient("BlueBerry",      32, 27, 32, 16, 0x63ADD4, 0x225791, 0x245471, true),
            new Ingredient("WhiteSpeckled",  30, 17, 30, 13, 0xE7E7DE, 0xF8F7EE, 0x303332),
            new Ingredient("LemonSlice",     32, 16, 32, 14, 0xD6D580, 0xF7EFA2, 0xE3BE35),
            new Ingredient("PurpleGrape",    34, 33, 34, 21, 0x8881C3, 0x8881C3, 0x5B4B80, true),
            new Ingredient("OrangeWedge",    36, 17, 22, 13, 0xD47A2C, 0xF5A741, 0xD77829),
            new Ingredient("YellowTrapezoid",34, 20, 25, 15, 0xD6AA28, 0xF7D847, 0xD1A325),
            new Ingredient("KiwiTriangle",   33, 17, 30, 13, 0x82A837, 0xB5D834, 0xEEF1AE),
            new Ingredient("Starfruit",      35, 17, 35, 13, 0x86B454, 0xBBDB70, 0xEEE58C),
        };

        [MenuItem("ToyFactory/키팅 재료 프리팹 만들기", false, 30)]
        public static void Build()
        {
            var shader = Shader.Find("Universal Render Pipeline/Lit");
            if (shader == null) throw new InvalidOperationException("URP Lit 셰이더를 찾지 못했습니다.");

            EnsureFolder("Assets/ToyFactory/Prefabs");
            EnsureFolder(Root);
            EnsureFolder(Geometry);
            EnsureFolder(Surface);
            var friction = LoadOrCreate(Surface + "/IngredientContact.asset", () => new PhysicsMaterial
            {
                staticFriction = 0.65f, dynamicFriction = 0.5f, bounciness = 0.02f
            });

            foreach (Ingredient ingredient in Ingredients)
                BuildPrefab(ingredient, shader, friction);

            AssetDatabase.SaveAssets();
            Debug.Log($"[ToyFactory] 키팅 재료 프리팹 {Ingredients.Length}종이 준비됐습니다. {Root}");
            Selection.activeObject = AssetDatabase.LoadAssetAtPath<GameObject>(Root + "/PinkBerry.prefab");
            EditorGUIUtility.PingObject(Selection.activeObject);
        }

        [MenuItem("ToyFactory/키트박스와 뚜껑 프리팹 만들기", false, 31)]
        public static void BuildContainers()
        {
            var shader = Shader.Find("Universal Render Pipeline/Lit");
            if (shader == null) throw new InvalidOperationException("URP Lit 셰이더를 찾지 못했습니다.");
            EnsureFolder("Assets/ToyFactory/Prefabs");
            EnsureFolder(Root);
            EnsureFolder(Surface);
            Material board = MaterialFor(shader, 0xE9E8E5);

            GameObject box = SaveContainer("KitBox", 0.045f, root => BuildBox(root, board));
            SaveContainer("KitBoxLid", 0.018f, root => BuildLid(root, board));
            AssetDatabase.SaveAssets();
            Selection.activeObject = box;
            EditorGUIUtility.PingObject(box);
            Debug.Log($"[ToyFactory] 5칸 키트박스와 뚜껑 프리팹을 {Root}에 저장했습니다.");
        }

        static GameObject SaveContainer(string name, float mass, Action<Transform> build)
        {
            string path = $"{Root}/{name}.prefab";
            var existing = AssetDatabase.LoadAssetAtPath<GameObject>(path);
            if (existing != null) return existing;

            var root = new GameObject(name);
            try
            {
                build(root.transform);
                var body = root.AddComponent<Rigidbody>();
                body.mass = mass;
                body.interpolation = RigidbodyInterpolation.Interpolate;
                body.collisionDetectionMode = CollisionDetectionMode.ContinuousDynamic;
                return PrefabUtility.SaveAsPrefabAsset(root, path)
                    ?? throw new InvalidOperationException($"프리팹 저장 실패: {path}");
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(root);
            }
        }

        static void BuildBox(Transform root, Material material)
        {
            float wallHeight = BoxHeight - Board;
            float wallY = Board + wallHeight * 0.5f;
            float insideDepth = BoxDepth - 2f * Board;
            Panel(root, "Bottom", new Vector3(BoxWidth, Board, BoxDepth), Vector3.up * (Board * 0.5f), material);
            float sideY = Board + SideWallHeight * 0.5f;
            float sideZ = (BoxDepth - Board) * 0.5f;
            float endX = (BoxWidth - Board) * 0.5f;
            var sideSize = new Vector3(BoxWidth, SideWallHeight, Board);
            var endSize = new Vector3(Board, wallHeight, insideDepth);
            Panel(root, "FrontWall", sideSize, new Vector3(0f, sideY, sideZ), material);
            Panel(root, "BackWall", sideSize, new Vector3(0f, sideY, -sideZ), material);
            Panel(root, "LeftWall", endSize, new Vector3(-endX, wallY, 0f), material);
            Panel(root, "RightWall", endSize, new Vector3(endX, wallY, 0f), material);

            float slotWidth = (BoxWidth - (SlotCount + 1) * Board) / SlotCount;
            for (int i = 0; i < SlotCount; i++)
            {
                float left = -BoxWidth * 0.5f + Board + i * (slotWidth + Board);
                Point(root, $"Slot_{i + 1:00}", new Vector3(left + slotWidth * 0.5f, Board, 0f));
                if (i < SlotCount - 1)
                    Panel(root, $"Divider_{i + 1:00}", new Vector3(Board, SideWallHeight, insideDepth),
                        new Vector3(left + slotWidth + Board * 0.5f, sideY, 0f), material);
            }
            Point(root, "LidSeat", Vector3.up * BoxHeight);
        }

        static void BuildLid(Transform root, Material material)
        {
            const float clearance = 0.0005f; // 박스와 뚜껑 사이 한쪽 여유
            const float skirt = 0.025f;
            const float handleWidth = 0.10f;
            const float handleHeight = 0.012f;
            float depth = BoxDepth + 2f * (clearance + Board);

            // 루트는 박스 윗면에 맞춘다. 긴 양쪽 벽만 내려오는 ㄷ자 단면이다.
            Panel(root, "LidPlate", new Vector3(BoxWidth, Board, depth), Vector3.up * (Board * 0.5f), material);
            Vector3 wallSize = new Vector3(BoxWidth, skirt, Board);
            float z = (depth - Board) * 0.5f;
            Panel(root, "FrontWall", wallSize, new Vector3(0f, -skirt * 0.5f, z), material);
            Panel(root, "BackWall", wallSize, new Vector3(0f, -skirt * 0.5f, -z), material);
            Vector3 handle = Vector3.up * (Board + handleHeight * 0.5f);
            Panel(root, "Handle", new Vector3(handleWidth, handleHeight, 2f * Board), handle, material);
            Point(root, "HandleGrasp", handle);
        }

        static void AddRim(Transform root, float width, float depth, float height, float y, Material material)
        {
            float z = (depth - Board) * 0.5f;
            float x = (width - Board) * 0.5f;
            Panel(root, "FrontWall", new Vector3(width, height, Board), new Vector3(0f, y, z), material);
            Panel(root, "BackWall", new Vector3(width, height, Board), new Vector3(0f, y, -z), material);
            Panel(root, "LeftWall", new Vector3(Board, height, depth - 2f * Board), new Vector3(-x, y, 0f), material);
            Panel(root, "RightWall", new Vector3(Board, height, depth - 2f * Board), new Vector3(x, y, 0f), material);
        }

        static void Panel(Transform root, string name, Vector3 size, Vector3 center, Material material)
        {
            var panel = GameObject.CreatePrimitive(PrimitiveType.Cube);
            panel.name = name;
            panel.transform.SetParent(root, false);
            panel.transform.localPosition = center;
            panel.transform.localScale = size;
            panel.GetComponent<MeshRenderer>().sharedMaterial = material;
        }

        static void BuildPrefab(Ingredient ingredient, Shader shader, PhysicsMaterial friction)
        {
            string prefabPath = $"{Root}/{ingredient.Name}.prefab";
            if (AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath) != null) return;

            Vector2[] outline = Outline(ingredient.Name);
            Mesh visual = LoadOrCreate($"{Geometry}/{ingredient.Name}.asset", () => MakeMesh(ingredient, outline, false));
            Mesh collision = LoadOrCreate($"{Geometry}/{ingredient.Name}_Collision.asset", () => MakeMesh(ingredient, outline, true));
            var root = new GameObject(ingredient.Name);
            try
            {
                var renderer = root.AddComponent<MeshRenderer>();
                root.AddComponent<MeshFilter>().sharedMesh = visual;
                renderer.sharedMaterials = new[]
                {
                    MaterialFor(shader, ingredient.Base), MaterialFor(shader, ingredient.Accent),
                    MaterialFor(shader, ingredient.Mark), MaterialFor(shader, 0x4B3E22)
                };

                var collider = root.AddComponent<MeshCollider>();
                collider.sharedMesh = collision;
                collider.convex = true;
                collider.sharedMaterial = friction;
                var body = root.AddComponent<Rigidbody>();
                body.mass = ingredient.Mass;
                body.interpolation = RigidbodyInterpolation.Interpolate;
                body.collisionDetectionMode = CollisionDetectionMode.ContinuousDynamic;

                Point(root.transform, "GraspCenter", ingredient.Size.y * 0.5f);
                Point(root.transform, "GraspApproach", ingredient.Size.y + 0.03f);
                if (PrefabUtility.SaveAsPrefabAsset(root, prefabPath) == null)
                    throw new InvalidOperationException($"프리팹 저장 실패: {prefabPath}");
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(root);
            }
        }

        static Mesh MakeMesh(Ingredient ingredient, Vector2[] outline, bool collision)
        {
            var mesh = new MeshBuilder();
            if (ingredient.Rounded)
            {
                float[,] berry = { { 0.56f, 0f }, { 0.87f, 0.17f }, { 1f, 0.47f }, { 0.91f, 0.77f }, { 0.64f, 0.94f }, { 0.28f, 1f } };
                if (collision)
                {
                    mesh.Loft(Circle(16), ingredient.Size, berry, false, false);
                }
                else
                {
                    float[,] bore = { { 0.26f, 0f }, { 0.56f, 0f }, { 0.87f, 0.17f }, { 1f, 0.47f }, { 0.91f, 0.77f },
                        { 0.64f, 0.94f }, { 0.42f, 1f }, { 0.26f, 0.99f }, { 0.24f, 0.96f } };
                    mesh.Loft(outline, ingredient.Size, bore, true, true);
                    if (ingredient.Name == "PinkBerry" || ingredient.Name == "RedBerry")
                        BerrySeeds(mesh, ingredient.Size);
                }
            }
            else
            {
                float[,] bevel = { { 0.91f, 0f }, { 1f, 0.09f }, { 1f, 0.91f }, { 0.91f, 1f } };
                if (collision)
                {
                    // 볼록 헐은 별의 골을 포함한 파지 외곽으로 쓰며, PhysX 삼각형 제한보다 작게 유지한다.
                    if (ingredient.Name == "Starfruit") outline = Circle(12);
                    var coarse = new List<Vector2>();
                    int step = Mathf.Max(1, Mathf.CeilToInt(outline.Length / 16f));
                    for (int i = 0; i < outline.Length; i += step) coarse.Add(outline[i]);
                    mesh.Loft(coarse.ToArray(), ingredient.Size, bevel, false, false);
                }
                else
                {
                    mesh.Loft(outline, ingredient.Size, bevel, false, false);
                    Decorate(mesh, ingredient, outline);
                }
            }
            return mesh.ToMesh(ingredient.Name + (collision ? "_Collision" : ""), collision ? 1 : 4);
        }

        static Vector2[] Outline(string name)
        {
            switch (name)
            {
                case "WhiteSpeckled": return RoundedPolygon(new[] { new Vector2(1, 1), new Vector2(-1, 1), new Vector2(-1, -1), new Vector2(1, -1) });
                case "YellowTrapezoid": return RoundedPolygon(new[] { new Vector2(.72f, 1), new Vector2(-.72f, 1), new Vector2(-1, -1), new Vector2(1, -1) });
                case "KiwiTriangle": return RoundedPolygon(new[] { new Vector2(0, 1), new Vector2(-1, -1), new Vector2(1, -1) });
                case "OrangeWedge":
                    var arch = new Vector2[21];
                    for (int i = 0; i < arch.Length; i++)
                    {
                        float a = Mathf.PI * i / (arch.Length - 1);
                        arch[i] = new Vector2(Mathf.Cos(a), 2f * Mathf.Sin(a) - 1f);
                    }
                    return RoundedPolygon(arch);
                case "Starfruit":
                    Vector2[] star = Circle(10);
                    for (int i = 1; i < star.Length; i += 2) star[i] *= 0.65f;
                    return RoundedPolygon(star);
                default: return Circle(48);
            }
        }

        static Vector2[] Circle(int count)
        {
            var ring = new Vector2[count];
            for (int i = 0; i < count; i++)
            {
                float angle = i * (2f * Mathf.PI / count);
                ring[i] = new Vector2(Mathf.Cos(angle), Mathf.Sin(angle));
            }
            return ring;
        }

        static Vector2[] RoundedPolygon(Vector2[] corners)
        {
            var result = new List<Vector2>(corners.Length * 4);
            for (int i = 0; i < corners.Length; i++)
            {
                Vector2 corner = corners[i];
                Vector2 before = Vector2.Lerp(corner, corners[(i + corners.Length - 1) % corners.Length], .16f);
                Vector2 after = Vector2.Lerp(corner, corners[(i + 1) % corners.Length], .16f);
                for (int sample = 0; sample < 4; sample++)
                {
                    float t = sample / 3f;
                    result.Add(Vector2.Lerp(Vector2.Lerp(before, corner, t), Vector2.Lerp(corner, after, t), t));
                }
            }
            // 둥글게 깎인 외곽의 최종 너비와 깊이를 치수표의 값에 맞춘다.
            float minX = float.MaxValue, maxX = float.MinValue, minY = float.MaxValue, maxY = float.MinValue;
            foreach (Vector2 p in result)
            {
                minX = Mathf.Min(minX, p.x); maxX = Mathf.Max(maxX, p.x);
                minY = Mathf.Min(minY, p.y); maxY = Mathf.Max(maxY, p.y);
            }
            for (int i = 0; i < result.Count; i++)
                result[i] = new Vector2(2f * Mathf.InverseLerp(minX, maxX, result[i].x) - 1f,
                    2f * Mathf.InverseLerp(minY, maxY, result[i].y) - 1f);
            return result.ToArray();
        }

        static void Decorate(MeshBuilder mesh, Ingredient item, Vector2[] outline)
        {
            Vector3 size = item.Size;
            const float top = 1.004f;
            switch (item.Name)
            {
                case "WhiteSpeckled":
                    var rng = new System.Random(18);
                    for (int row = 0; row < 5; row++)
                        for (int col = 0; col < 4; col++)
                            mesh.Dot(size, new Vector2(-.62f + .40f * col + (float)rng.NextDouble() * .12f,
                                -.66f + .30f * row + (float)rng.NextDouble() * .11f), .035f, .054f, top, 2);
                    break;
                case "YellowTrapezoid":
                    for (int i = -1; i <= 1; i++)
                        mesh.Line(size, new Vector2(i * .37f, -.61f), new Vector2(i * .31f, .61f), .022f, top, 2);
                    break;
                case "LemonSlice":
                    for (int i = 0; i < 3; i++)
                        mesh.Sector(size, Vector2.zero, 2.0944f * i, .38f, .73f, top, 2);
                    Seeds(mesh, size, 5, .21f, top, 3);
                    break;
                case "OrangeWedge":
                    for (int i = 1; i <= 8; i++)
                    {
                        float angle = Mathf.PI * i / 9f;
                        mesh.Line(size, new Vector2(0, -.73f), new Vector2(.77f * Mathf.Cos(angle), 1.55f * Mathf.Sin(angle) - .79f), .014f, top, 2);
                    }
                    break;
                case "KiwiTriangle":
                    for (int i = -3; i <= 3; i++)
                    {
                        mesh.Line(size, new Vector2(.035f * i, .50f), new Vector2(.19f * i, -.53f + Mathf.Abs(i) * .08f), .012f, top, 2);
                        mesh.Dot(size, new Vector2(.115f * i, -.22f + Mathf.Abs(i) * .05f), .019f, .033f, top + .003f, 3);
                    }
                    break;
                case "Starfruit":
                    mesh.Cap(outline, size, .75f, top, true, 2);
                    Seeds(mesh, size, 5, .23f, top + .004f, 3);
                    break;
            }
        }

        static void Seeds(MeshBuilder mesh, Vector3 size, int count, float radius, float y, int material)
        {
            foreach (Vector2 direction in Circle(count))
                mesh.Line(size, direction * radius, direction * (radius + .10f), .023f, y, material);
        }

        static void BerrySeeds(MeshBuilder mesh, Vector3 size)
        {
            // 작은 마커를 표면 접선 방향으로 눕혀 보어와 구분한다.
            for (int band = 0; band < 3; band++)
            {
                float height = band == 0 ? .22f : band == 1 ? .51f : .74f;
                float radius = band == 0 ? .895f : band == 1 ? .988f : .923f;
                for (int i = 0; i < 14; i++)
                {
                    float angle = (i + band * .43f) * (2f * Mathf.PI / 14);
                    float sin = Mathf.Sin(angle), cos = Mathf.Cos(angle);
                    var center = new Vector3(size.x * .5f * radius * cos, size.y * height, size.z * .5f * radius * sin);
                    var horizontal = new Vector3(sin, 0, -cos) * .00048f;
                    var vertical = Vector3.up * .00078f;
                    mesh.Spot(center, horizontal, vertical, 2);
                }
            }
        }

        static void Point(Transform parent, string name, float y)
        {
            Point(parent, name, Vector3.up * y);
        }

        static void Point(Transform parent, string name, Vector3 position)
        {
            var point = new GameObject(name).transform;
            point.SetParent(parent, false);
            point.localPosition = position;
        }

        static Material MaterialFor(Shader shader, uint rgb)
        {
            return LoadOrCreate($"{Surface}/Color_{rgb:X6}.mat", () =>
            {
                var mat = new Material(shader);
                mat.SetColor("_BaseColor", new Color32((byte)(rgb >> 16), (byte)(rgb >> 8), (byte)rgb, 255));
                mat.SetFloat("_Smoothness", .27f);
                return mat;
            });
        }

        static T LoadOrCreate<T>(string path, Func<T> create) where T : UnityEngine.Object
        {
            T asset = AssetDatabase.LoadAssetAtPath<T>(path);
            if (asset != null) return asset;
            asset = create();
            AssetDatabase.CreateAsset(asset, path);
            return asset;
        }

        static void EnsureFolder(string path)
        {
            if (!AssetDatabase.IsValidFolder(path))
                AssetDatabase.CreateFolder(System.IO.Path.GetDirectoryName(path).Replace('\\', '/'), System.IO.Path.GetFileName(path));
        }

        sealed class MeshBuilder
        {
            readonly List<Vector3> vertices = new List<Vector3>();
            readonly List<int>[] faces = { new List<int>(), new List<int>(), new List<int>(), new List<int>() };

            int Add(Vector3 p) { vertices.Add(p); return vertices.Count - 1; }

            void Face(int a, int b, int c, int material)
            {
                faces[material].Add(a); faces[material].Add(b); faces[material].Add(c);
            }

            static Vector3 Pos(Vector2 p, Vector3 size, float y) =>
                new Vector3(p.x * size.x * .5f, y * size.y, p.y * size.z * .5f);

            public void Loft(Vector2[] rim, Vector3 size, float[,] profile, bool bore, bool colorBore)
            {
                int rings = profile.GetLength(0), count = rim.Length;
                int first = vertices.Count;
                for (int ring = 0; ring < rings; ring++)
                    foreach (Vector2 p in rim)
                    {
                        float radius = profile[ring, 0];
                        if (colorBore && ring == 6)
                            radius *= 1f + .12f * Mathf.Cos(6f * Mathf.Atan2(p.y, p.x));
                        Add(Pos(p * radius, size, profile[ring, 1]));
                    }
                for (int ring = 0; ring < (bore ? rings : rings - 1); ring++)
                {
                    int lower = first + ring * count;
                    int upper = first + (ring + 1) % rings * count;
                    int material = !colorBore ? 0 : ring >= 7 ? 3 : ring >= 6 ? 1 : 0;
                    for (int i = 0; i < count; i++)
                    {
                        int next = (i + 1) % count;
                        Face(lower + i, upper + i, lower + next, material);
                        Face(lower + next, upper + i, upper + next, material);
                    }
                }
                if (!bore)
                {
                    Cap(rim, size, profile[0, 0], profile[0, 1], false, 0);
                    Cap(rim, size, profile[rings - 1, 0], profile[rings - 1, 1], true, faces.Length > 1 ? 1 : 0);
                }
            }

            public void Cap(Vector2[] rim, Vector3 size, float radius, float y, bool up, int material)
            {
                int center = Add(Pos(Vector2.zero, size, y));
                foreach (Vector2 p in rim) Add(Pos(p * radius, size, y));
                for (int i = 0; i < rim.Length; i++)
                {
                    int a = center + 1 + i, b = center + 1 + (i + 1) % rim.Length;
                    if (up) Face(center, b, a, material);
                    else Face(center, a, b, material);
                }
            }

            public void Dot(Vector3 size, Vector2 center, float width, float height, float y, int material)
            {
                Spot(Pos(center, size, y), Vector3.right * (width * size.x * .5f),
                    Vector3.back * (height * size.z * .5f), material);
            }

            public void Spot(Vector3 center, Vector3 horizontal, Vector3 vertical, int material)
            {
                int first = Add(center + vertical);
                int right = Add(center + horizontal);
                int bottom = Add(center - vertical);
                int left = Add(center - horizontal);
                Face(first, bottom, right, material);
                Face(first, left, bottom, material);
            }

            public void Line(Vector3 size, Vector2 a, Vector2 b, float width, float y, int material)
            {
                Vector2 delta = (b - a).normalized;
                Vector2 offset = new Vector2(-delta.y, delta.x) * width;
                int start = Add(Pos(a, size, y));
                int left = Add(Pos(b + offset, size, y));
                int finish = Add(Pos(b + delta * width, size, y));
                int right = Add(Pos(b - offset, size, y));
                Face(start, left, finish, material);
                Face(start, finish, right, material);
            }

            public void Sector(Vector3 size, Vector2 center, float angle, float halfWidth, float radius, float y, int material)
            {
                int start = Add(Pos(center + new Vector2(Mathf.Cos(angle), Mathf.Sin(angle)) * .14f, size, y));
                for (int i = 0; i <= 8; i++)
                {
                    float ray = angle + Mathf.Lerp(-halfWidth, halfWidth, i / 8f);
                    Add(Pos(center + new Vector2(Mathf.Cos(ray), Mathf.Sin(ray)) * radius, size, y));
                    if (i > 0) Face(start, start + 1 + i, start + i, material);
                }
            }

            public Mesh ToMesh(string name, int materialCount)
            {
                var mesh = new Mesh { name = name, subMeshCount = materialCount };
                mesh.SetVertices(vertices);
                if (materialCount == 1)
                {
                    var all = new List<int>();
                    foreach (List<int> part in faces) all.AddRange(part);
                    mesh.SetTriangles(all, 0);
                }
                else
                {
                    for (int i = 0; i < materialCount; i++) mesh.SetTriangles(faces[i], i);
                }
                mesh.RecalculateNormals();
                mesh.RecalculateBounds();
                return mesh;
            }
        }
    }
}
