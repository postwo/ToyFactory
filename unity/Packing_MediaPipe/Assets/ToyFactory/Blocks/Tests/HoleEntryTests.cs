using System;
using System.Linq;
using NUnit.Framework;
using UnityEditor;
using UnityEngine;

namespace ToyFactory.Blocks.Tests
{
    public class HoleEntryTests
    {
        const string Catalog = "Assets/ToyFactory/Blocks/fruit_blocks.json";
        const string Prefabs = "Assets/ToyFactory/Prefabs/Kitting/Prefab/";

        static FruitBlockCatalog Load() =>
            FruitBlockCatalog.Parse(AssetDatabase.LoadAssetAtPath<TextAsset>(Catalog).text);

        // 위 면은 x 에 따라 기울고(y = 1 + 0.5x), 아래 면은 y = -1 인 판
        static readonly Vector3[] Vertices =
        {
            new Vector3(-2, 0, -2), new Vector3(2, 2, -2), new Vector3(2, 2, 2), new Vector3(-2, 0, 2),
            new Vector3(-2, -1, -2), new Vector3(2, -1, -2), new Vector3(2, -1, 2), new Vector3(-2, -1, 2),
        };
        static readonly int[] Triangles = { 0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7 };

        [Test]
        public void SlopedEntryUsesMiddleOfRim()
        {
            var top = HoleRim.Measure(Vertices, Triangles, 1f, 32, 1);
            Assert.AreEqual(1f, top.Mean, 1e-4f);
            Assert.AreEqual(0.5f, top.Min, 1e-4f);
            Assert.AreEqual(1.5f, top.Max, 1e-4f);
        }

        [Test]
        public void BottomSideTakesLowestSurface()
        {
            Assert.AreEqual(-1f, HoleRim.Measure(Vertices, Triangles, 1f, 32, -1).Mean, 1e-4f);
        }

        [Test]
        public void MissingSurfaceIsAnError()
        {
            Assert.Throws<InvalidOperationException>(() => HoleRim.Measure(Vertices, Triangles, 5f, 8, 1));
        }

        [Test]
        public void CatalogHasTenUniqueNames()
        {
            var blocks = Load().blocks;
            Assert.AreEqual(10, blocks.Length);
            Assert.AreEqual(10, blocks.Select(b => b.model).Distinct().Count());
            Assert.AreEqual(10, blocks.Select(b => b.classId).Distinct().Count());
            Assert.AreEqual(10, blocks.Select(b => b.prefab).Distinct().Count());
        }

        [TestCase("strawberry", "watermelon")]
        [TestCase("pink_strawberry", "strawberry")]
        [TestCase("cracker", "dragonfruit")]
        public void RenamedModelsMapToTeamIds(string model, string classId)
        {
            Assert.AreEqual(classId, Load().ByModel(model).classId);
        }

        [Test]
        public void EveryPrefabShowsItsModelAndHasBothEntries()
        {
            foreach (var block in Load().blocks)
            {
                var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(Prefabs + block.prefab + ".prefab");
                var meshes = prefab.GetComponentsInChildren<MeshFilter>(true);
                Assert.IsTrue(meshes.Any(m => AssetDatabase.GetAssetPath(m.sharedMesh).EndsWith("/" + block.model + ".dae")),
                    $"{block.prefab}: {block.model}.dae 를 쓰지 않음");

                var entries = prefab.GetComponent<HoleEntries>();
                Assert.IsNotNull(entries, block.prefab);
                Assert.AreSame(prefab.transform, entries.EntryA.parent);
                Assert.AreSame(prefab.transform, entries.EntryB.parent);
                Assert.AreEqual(HoleEntries.EntryAName, entries.EntryA.name);
                Assert.AreEqual(HoleEntries.EntryBName, entries.EntryB.name);
                Vector3 a = entries.EntryA.localPosition, b = entries.EntryB.localPosition;

                // 두 점은 메시 좌표의 구멍 축(Z) 위에 있고 A 가 +Z 쪽이다.
                var mesh = meshes.Single(m => AssetDatabase.GetAssetPath(m.sharedMesh).EndsWith("/" + block.model + ".dae"));
                Matrix4x4 toMesh = mesh.transform.worldToLocalMatrix * prefab.transform.localToWorldMatrix;
                a = toMesh.MultiplyPoint3x4(a);
                b = toMesh.MultiplyPoint3x4(b);
                Assert.AreEqual(0f, new Vector2(a.x, a.y).magnitude, 1e-5f, block.prefab);
                Assert.AreEqual(0f, new Vector2(b.x, b.y).magnitude, 1e-5f, block.prefab);
                Assert.Greater(a.z, 0.005f, block.prefab);
                Assert.Less(b.z, -0.005f, block.prefab);
            }
        }
    }
}
