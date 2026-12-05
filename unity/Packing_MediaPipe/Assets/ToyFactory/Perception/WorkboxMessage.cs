// 작업박스 인식과 키팅 진행 토픽의 JSON (ros/vision/kitting/publish_workbox.py, kitting_topics.py)
using System;
using System.Collections.Generic;
using UnityEngine;

namespace ToyFactory.Perception
{
    // 아래 클래스의 필드 이름은 토픽 JSON 의 키와 같아야 JsonUtility 가 읽는다.
    [Serializable]
    public class WorkboxItem
    {
        public string fruit;
        public string status;
        /// <summary>FR5 베이스 기준 [mm]. 사람이 맞춘 보정이 들어간 값</summary>
        public double x;
        public double y;
        /// <summary>재료 윗면 높이 [mm]</summary>
        public double z;
        public bool hole_visible;
    }

    [Serializable]
    public class WorkboxMessage
    {
        public const string BaseFrame = "fr5_base_mm";

        public string frame;
        public WorkboxItem[] items;

        /// <summary>좌표 기준이 다르거나 목록이 없는 메시지는 읽지 않는다. 빈 목록은 박스가 빈 것이라 읽는다.</summary>
        public static bool TryParse(string json, out WorkboxMessage message)
        {
            message = JsonMessage.Read<WorkboxMessage>(json);
            if (message != null && message.frame == BaseFrame && message.items != null) return true;

            message = null;
            return false;
        }

        /// <summary>놓을 수 있는 항목. 종류를 모르는 것은 빼고, 같은 종류가 겹치면 확실한(ok) 것을 남긴다.</summary>
        public ICollection<WorkboxItem> Placeable()
        {
            var byFruit = new Dictionary<string, WorkboxItem>();
            foreach (WorkboxItem item in items)
            {
                if (item == null || string.IsNullOrEmpty(item.fruit) || item.status == "uncertain") continue;

                if (!byFruit.TryGetValue(item.fruit, out WorkboxItem current)
                    || (current.status != "ok" && item.status == "ok"))
                    byFruit[item.fruit] = item;
            }

            return byFruit.Values;
        }
    }

    [Serializable]
    public class PickedMessage
    {
        public string @event;
        public string item;
        /// <summary>넣으러 가는 키팅박스 칸 번호. 1번부터. 없으면 0</summary>
        public int target_slot;

        public static bool TryParse(string json, out PickedMessage message)
        {
            message = JsonMessage.Read<PickedMessage>(json);
            if (message != null && message.@event == "picked" && !string.IsNullOrEmpty(message.item)) return true;

            message = null;
            return false;
        }
    }

    [Serializable]
    public class PlacedMessage
    {
        public string @event;
        public string item;
        /// <summary>키팅박스 칸 번호. 1번부터</summary>
        public int slot;

        public static bool TryParse(string json, out PlacedMessage message)
        {
            message = JsonMessage.Read<PlacedMessage>(json);
            if (message != null && message.@event == "placed" && !string.IsNullOrEmpty(message.item)
                && message.slot >= 1) return true;

            message = null;
            return false;
        }
    }

    static class JsonMessage
    {
        public static T Read<T>(string json) where T : class
        {
            if (string.IsNullOrEmpty(json)) return null;

            try
            {
                return JsonUtility.FromJson<T>(json);
            }
            catch (ArgumentException)
            {
                return null;
            }
        }
    }
}
