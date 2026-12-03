using System;
using UnityEngine;

namespace ToyFactory.Blocks
{
    /// <summary>블록 하나의 이름들. 값은 fruit_blocks.json 이 기준이다.</summary>
    [Serializable]
    public class FruitBlockName
    {
        public string model;
        public string classId;
        public string labelKo;
        public string prefab;
    }

    /// <summary>fruit_blocks.json 을 읽는다. 모형 이름과 팀 클래스 이름이 달라서 반드시 이 표를 거친다.</summary>
    [Serializable]
    public class FruitBlockCatalog
    {
        public FruitBlockName[] blocks;

        public static FruitBlockCatalog Parse(string json)
        {
            var catalog = JsonUtility.FromJson<FruitBlockCatalog>(json);
            if (catalog == null || catalog.blocks == null || catalog.blocks.Length == 0)
                throw new ArgumentException("블록 이름 표가 비어 있습니다");
            return catalog;
        }

        public FruitBlockName ByModel(string model)
        {
            return Array.Find(blocks, b => b.model == model)
                ?? throw new ArgumentException($"모르는 모형 이름: {model}");
        }
    }
}
