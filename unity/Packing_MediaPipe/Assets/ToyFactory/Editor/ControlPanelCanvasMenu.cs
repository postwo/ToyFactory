// 관제 화면 Canvas 를 씬에 만들어 주는 에디터 메뉴.
//
// 만들어 주는 것은 진짜 GameObject 라서, 만든 뒤에는 에디터에서 직접 옮기고 고치면 된다.
// 스크립트 연결도 Inspector 에 보이게 심는다 (Button 의 On Click () 에 그대로 뜬다).
//
// 글꼴 참고: 프로젝트에 폰트 에셋이 없어서 여기서는 유니티 기본 글꼴을 붙인다. 한글은
// 재생할 때 ControlPanelUgui 가 OS 한글 글꼴(맑은 고딕 등)로 바꿔 끼운다. 에디터에서도
// 한글을 보려면 관제 화면의 Font 칸에 한글 폰트 에셋을 하나 넣으면 된다.
using ToyFactory.Control;
using UnityEditor;
using UnityEditor.Events;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Events;
using UnityEngine.EventSystems;
using UnityEngine.InputSystem.UI;
using UnityEngine.UI;

namespace ToyFactory.EditorTools
{
    public static class ControlPanelCanvasMenu
    {
        const string k_ObjectName = "ControlPanel";

        static readonly Color k_Paper = new Color32(0x10, 0x12, 0x14, 0xFF);
        static readonly Color k_Sheet = new Color32(0x17, 0x1A, 0x1D, 0xFF);
        static readonly Color k_Sunk = new Color32(0x1F, 0x23, 0x27, 0xFF);
        static readonly Color k_Rule = new Color32(0x2B, 0x2F, 0x33, 0xFF);
        static readonly Color k_Ink = new Color32(0xE8, 0xEA, 0xE5, 0xFF);
        static readonly Color k_Ink2 = new Color32(0xB6, 0xBB, 0xB7, 0xFF);
        static readonly Color k_Ink3 = new Color32(0x8E, 0x95, 0x91, 0xFF);

        static Font s_Font;
        static Sprite s_Sprite;

        [MenuItem("ToyFactory/관제 화면 올리기", false, 30)]
        static void Create()
        {
            var existing = Object.FindAnyObjectByType<ControlPanelUgui>();
            if (existing != null)
            {
                Debug.Log("[ToyFactory] 씬에 관제 화면이 이미 있습니다.");
                Selection.activeGameObject = existing.gameObject;
                EditorGUIUtility.PingObject(existing);
                return;
            }

            // 유니티 6 은 LegacyRuntime.ttf, 그 전은 Arial.ttf 다.
            s_Font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
            if (s_Font == null) s_Font = Resources.GetBuiltinResource<Font>("Arial.ttf");
            // Image 의 Filled 모드는 스프라이트가 있어야 fillAmount 가 먹는다.
            s_Sprite = AssetDatabase.GetBuiltinExtraResource<Sprite>("UI/Skin/UISprite.psd");

            EnsureEventSystem();

            GameObject canvasGo = BuildCanvas();
            var panel = Undo.AddComponent<ControlPanelUgui>(canvasGo);

            Transform root = Column(canvasGo.transform, "Root", 10, 8);
            StretchInside(root);
            Background(root, k_Paper, false);

            BuildHeader(root, panel);
            BuildBand(root, panel);
            BuildColumns(root, panel);
            BuildButtons(root, panel);

            EditorUtility.SetDirty(panel);
            EditorSceneManager.MarkSceneDirty(canvasGo.scene);

            Selection.activeGameObject = canvasGo;
            EditorGUIUtility.PingObject(canvasGo);
            Debug.Log("[ToyFactory] 관제 화면을 올렸습니다. 재생하면 시연 데이터로 채워지고, " +
                "아래 버튼이 가짜 /operator_command · /kit_event 를 보냅니다.");
        }

        // ───── 뼈대 ─────

        static GameObject BuildCanvas()
        {
            var go = new GameObject(k_ObjectName);
            Undo.RegisterCreatedObjectUndo(go, "관제 화면 올리기");

            var canvas = Undo.AddComponent<Canvas>(go);
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            canvas.sortingOrder = 100;

            var scaler = Undo.AddComponent<CanvasScaler>(go);
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(1920f, 1080f);
            scaler.screenMatchMode = CanvasScaler.ScreenMatchMode.MatchWidthOrHeight;
            scaler.matchWidthOrHeight = 0.5f;

            Undo.AddComponent<GraphicRaycaster>(go);
            return go;
        }

        static void EnsureEventSystem()
        {
            if (Object.FindAnyObjectByType<EventSystem>() != null) return;
            var go = new GameObject("EventSystem");
            Undo.RegisterCreatedObjectUndo(go, "EventSystem 추가");
            Undo.AddComponent<EventSystem>(go);
            // 이 프로젝트는 새 Input System 전용이라 StandaloneInputModule 은 쓰지 않는다.
            Undo.AddComponent<InputSystemUIInputModule>(go);
        }

        static void BuildHeader(Transform parent, ControlPanelUgui panel)
        {
            Transform bar = Row(parent, "Header", 0, 12);
            Height(bar, 46f);

            Transform ident = Column(bar, "Ident", 0, 0);
            Width(ident, 340f);
            MakeText(ident, "Title", "ToyFactory 셀 관제", 18, k_Ink, FontStyle.Bold);
            MakeText(ident, "Subtitle", "키팅·꼬챙이 물류 로봇 · Unity 시뮬레이션 · 보기 전용", 11, k_Ink3, FontStyle.Normal);

            Flexible(Plain(bar, "Spacer"));

            ControlPanelRefs r = panel.Refs;
            r.HeadDestination = Readout(bar, "LIMO 목적지");
            r.HeadCell = Readout(bar, "셀 상태");
            r.HeadCycles = Readout(bar, "완성 사이클");
            r.HeadClock = Readout(bar, "경과");
        }

        static Text Readout(Transform parent, string label)
        {
            Transform box = Column(parent, "Readout_" + label, 0, 0);
            Width(box, 120f);
            MakeText(box, "Key", label, 10, k_Ink3, FontStyle.Normal);
            return MakeText(box, "Value", "—", 17, k_Ink, FontStyle.Bold);
        }

        static void BuildBand(Transform parent, ControlPanelUgui panel)
        {
            Transform band = Row(parent, "Band", 0, 8);
            Height(band, 100f);
            ControlPanelRefs r = panel.Refs;

            Transform slab = Column(band, "Slab", 10, 2);
            Width(slab, 260f);
            r.SlabBackground = Background(slab, ControlVocabulary.ToneColor(Tone.Wait), false);
            MakeText(slab, "Key", "LIMO 상태", 10, k_Paper, FontStyle.Normal);
            r.SlabTitle = MakeText(slab, "Title", "—", 22, k_Paper, FontStyle.Bold);
            r.SlabCode = MakeText(slab, "Code", "—", 11, k_Paper, FontStyle.Normal);
            r.SlabExit = MakeText(slab, "Exit", "—", 10, k_Paper, FontStyle.Normal);

            Transform flow = Row(band, "Flow", 0, 4);
            Flexible(flow);
            var steps = new FlowStepUi[8];
            for (int i = 0; i < steps.Length; i++) steps[i] = BuildFlowStep(flow, i);
            r.FlowSteps = steps;

            Transform voice = Column(band, "Voice", 10, 2);
            Width(voice, 280f);
            Background(voice, k_Sheet, false);
            r.VoiceText = MakeText(voice, "Text", "음성 안내 없음", 14, k_Ink3, FontStyle.Bold);
            r.VoiceMeta = MakeText(voice, "Meta", "/voice_event", 10, k_Ink3, FontStyle.Normal);
        }

        static FlowStepUi BuildFlowStep(Transform parent, int index)
        {
            Transform cell = Column(parent, "Step" + (index + 1), 0, 3);
            Flexible(cell);

            // 막대: 레이아웃 그룹을 두지 않아야 Fill 을 꽉 채워 늘릴 수 있다.
            Transform bar = Plain(cell, "Bar");
            Height(bar, 4f);
            Background(bar, k_Rule, false);
            Image fill = Filled(bar, k_Ink2);

            return new FlowStepUi
            {
                Title = MakeText(cell, "Title", "—", 12, k_Ink3, FontStyle.Bold),
                Subtitle = MakeText(cell, "Subtitle", "", 9, k_Ink3, FontStyle.Normal),
                Fill = fill
            };
        }

        static void BuildColumns(Transform parent, ControlPanelUgui panel)
        {
            Transform columns = Row(parent, "Columns", 0, 8);
            Flexible(columns);
            ControlPanelRefs r = panel.Refs;

            Transform left = Column(columns, "Left", 0, 8);
            Flexible(left);
            BuildCellSheet(left, r);
            BuildHandoverSheet(left, r);
            BuildSuctionSheet(left, r);

            Transform right = Column(columns, "Right", 0, 8);
            Flexible(right);
            BuildGaugeSheet(right, r);
            BuildTransitionSheet(right, r);
            BuildSystemSheet(right, r);
        }

        static void BuildCellSheet(Transform parent, ControlPanelRefs r)
        {
            Transform sheet = Sheet(parent, "CellSheet", "셀 작업", "/cell_status · FR5", out r.CellBadge);
            Flexible(sheet);
            r.CellLabel = MakeText(sheet, "Label", "—", 15, k_Ink, FontStyle.Bold);
            r.CellExit = MakeText(sheet, "Exit", "—", 10, k_Ink3, FontStyle.Normal);
            r.CellCause = KeyValue(sheet, "원인 코드");
            r.CellCard = KeyValue(sheet, "주문 카드");
            r.CellKitted = KeyValue(sheet, "담은 재료");
            r.CellSkewered = KeyValue(sheet, "꽂은 개수");
            r.CellSequence = MakeBlock(sheet, "Sequence", 5);
            r.CellCycles = KeyValue(sheet, "완성 사이클");
        }

        static void BuildHandoverSheet(Transform parent, ControlPanelRefs r)
        {
            Transform sheet = Sheet(parent, "HandoverSheet", "전달 감지", "/kit_event · PC 3 웹캠", out r.HandBadge);
            Flexible(sheet);
            r.HandPhase = MakeText(sheet, "Phase", "—", 13, k_Ink, FontStyle.Bold);
            r.HandKitZone = KeyValue(sheet, "키트박스 구역의 박스");
            r.HandLimoBox = KeyValue(sheet, "LIMO 적재함의 박스");
            r.HandCarried = KeyValue(sheet, "쥔 뒤 경과");

            Transform track = Plain(sheet, "CarryBar");
            Height(track, 6f);
            Background(track, k_Sunk, false);
            r.HandCarriedFill = Filled(track, ControlVocabulary.ToneColor(Tone.Wait));

            r.HandEvent = MakeText(sheet, "Event", "아직 발행된 /kit_event 가 없습니다", 11, k_Ink3, FontStyle.Normal);
        }

        static void BuildSuctionSheet(Transform parent, ControlPanelRefs r)
        {
            Transform sheet = Sheet(parent, "SuctionSheet", "흡착 하역", "/suction_status · MoveIt 2", out r.SucBadge);
            Flexible(sheet);
            r.SucLabel = MakeText(sheet, "Label", "—", 13, k_Ink, FontStyle.Bold);
            r.SucStep = KeyValue(sheet, "단계");
            r.SucVacuum = KeyValue(sheet, "진공 압력");
            r.SucRequest = KeyValue(sheet, "요청 번호");
        }

        static void BuildGaugeSheet(Transform parent, ControlPanelRefs r)
        {
            Transform sheet = Sheet(parent, "GaugeSheet", "주행·인식 지표", "/robot_status · /perception_stats", out _);
            Flexible(sheet);
            r.Gauges = MakeBlock(sheet, "Gauges", 6);
        }

        static void BuildTransitionSheet(Transform parent, ControlPanelRefs r)
        {
            Transform sheet = Sheet(parent, "TransitionSheet", "상태 전이", "/state_event · /cell_status", out _);
            Flexible(sheet);
            r.Transitions = MakeBlock(sheet, "Transitions", 10);
        }

        static void BuildSystemSheet(Transform parent, ControlPanelRefs r)
        {
            Transform sheet = Sheet(parent, "SystemSheet", "입력 토픽 · 우선순위", "끊김 기준은 계획안 9장", out _);
            Flexible(sheet);
            r.Topics = MakeBlock(sheet, "Topics", 7);
            MakeText(sheet, "PriorityKey", "우선순위 (지금 이기는 규칙)", 10, k_Ink3, FontStyle.Normal);
            r.Priority = MakeBlock(sheet, "Priority", 6);
            MakeText(sheet, "OperatorKey", "운영자 입력 /operator_command", 10, k_Ink3, FontStyle.Normal);
            r.Operator = MakeText(sheet, "Operator", "—", 13, k_Ink, FontStyle.Bold);
        }

        // ───── 버튼 ─────

        static void BuildButtons(Transform parent, ControlPanelUgui panel)
        {
            Transform bar = Row(parent, "SimControls", 8, 8);
            Height(bar, 48f);
            Background(bar, k_Sheet, false);

            var sim = Undo.AddComponent<SimControlButtons>(bar.gameObject);

            MakeButton(bar, "EstopButton", "비상정지", ControlVocabulary.ToneColor(Tone.Fault), k_Paper,
                new UnityAction(sim.OnEmergencyStop));
            MakeButton(bar, "ResumeButton", "재개", ControlVocabulary.ToneColor(Tone.Go), k_Paper,
                new UnityAction(sim.OnResume));
            MakeButton(bar, "HandedOverButton", "전달 완료", k_Sunk, k_Ink,
                new UnityAction(sim.OnHandedOver));
            MakeButton(bar, "CancelButton", "전달 취소(빈손)", k_Sunk, k_Ink,
                new UnityAction(sim.OnCancelNoObject));
            MakeButton(bar, "PersonButton", "사람 세우기", k_Sunk, k_Ink,
                new UnityAction(sim.OnTogglePerson));
            MakeButton(bar, "ResetButton", "리셋", k_Sunk, k_Ink,
                new UnityAction(sim.OnResetCell));

            Text status = MakeText(bar, "Status", "", 11, k_Ink3, FontStyle.Normal);
            Flexible(status.transform);

            var so = new SerializedObject(sim);
            so.FindProperty("m_Panel").objectReferenceValue = panel;
            so.FindProperty("m_Status").objectReferenceValue = status;
            so.ApplyModifiedPropertiesWithoutUndo();
            EditorUtility.SetDirty(sim);
        }

        static void MakeButton(Transform parent, string name, string label, Color background, Color ink, UnityAction action)
        {
            Transform go = Plain(parent, name);
            Width(go, 124f);
            Image image = Background(go, background, true);

            var button = Undo.AddComponent<Button>(go.gameObject);
            button.targetGraphic = image;

            Text text = MakeText(go, "Label", label, 13, ink, FontStyle.Bold);
            text.alignment = TextAnchor.MiddleCenter;
            StretchInside(text.transform);

            // Inspector 의 On Click () 에 그대로 보이도록 영구 연결로 심는다.
            UnityEventTools.AddPersistentListener(button.onClick, action);
        }

        // ───── 도우미 ─────

        static Transform Sheet(Transform parent, string name, string title, string meta, out Text badge)
        {
            Transform sheet = Column(parent, name, 8, 3);
            Background(sheet, k_Sheet, false);

            Transform head = Row(sheet, "Head", 0, 6);
            Height(head, 18f);
            MakeText(head, "Title", title, 13, k_Ink, FontStyle.Bold);
            Text metaText = MakeText(head, "Meta", meta, 10, k_Ink3, FontStyle.Normal);
            Flexible(metaText.transform);
            badge = MakeText(head, "Badge", "", 11, k_Ink3, FontStyle.Bold);
            Width(badge.transform, 160f);
            badge.alignment = TextAnchor.MiddleRight;
            return sheet;
        }

        static Text KeyValue(Transform parent, string key)
        {
            Transform row = Row(parent, "KV_" + key, 0, 6);
            Height(row, 17f);
            Text keyText = MakeText(row, "Key", key, 11, k_Ink3, FontStyle.Normal);
            Flexible(keyText.transform);
            Text value = MakeText(row, "Value", "—", 11, k_Ink, FontStyle.Normal);
            Width(value.transform, 190f);
            value.alignment = TextAnchor.MiddleRight;
            return value;
        }

        /// <summary>여러 줄을 한 Text 에 적는 칸. lines 만큼 높이를 잡아 둔다.</summary>
        static Text MakeBlock(Transform parent, string name, int lines)
        {
            Text text = MakeText(parent, name, "—", 11, k_Ink2, FontStyle.Normal);
            text.alignment = TextAnchor.UpperLeft;
            LayoutElement element = Element(text.transform);
            element.minHeight = lines * 14f;
            element.preferredHeight = lines * 14f;
            return text;
        }

        static Transform Plain(Transform parent, string name)
        {
            return NewUi(name, parent).transform;
        }

        static Transform Column(Transform parent, string name, int padding, float spacing)
        {
            GameObject go = NewUi(name, parent);
            Configure(go.AddComponent<VerticalLayoutGroup>(), padding, spacing);
            return go.transform;
        }

        static Transform Row(Transform parent, string name, int padding, float spacing)
        {
            GameObject go = NewUi(name, parent);
            Configure(go.AddComponent<HorizontalLayoutGroup>(), padding, spacing);
            return go.transform;
        }

        static void Configure(HorizontalOrVerticalLayoutGroup layout, int padding, float spacing)
        {
            layout.padding = new RectOffset(padding, padding, padding, padding);
            layout.spacing = spacing;
            layout.childControlWidth = true;
            layout.childControlHeight = true;
            layout.childForceExpandWidth = false;
            layout.childForceExpandHeight = false;
            layout.childAlignment = TextAnchor.UpperLeft;
        }

        static GameObject NewUi(string name, Transform parent)
        {
            var go = new GameObject(name, typeof(RectTransform));
            Undo.RegisterCreatedObjectUndo(go, "관제 화면 올리기");
            go.transform.SetParent(parent, false);
            return go;
        }

        static Image Background(Transform target, Color color, bool clickable)
        {
            var image = target.gameObject.AddComponent<Image>();
            image.sprite = s_Sprite;
            image.type = Image.Type.Sliced;
            image.color = color;
            image.raycastTarget = clickable;
            return image;
        }

        /// <summary>부모를 꽉 채우는 진행 막대. fillAmount 로 늘어난다.</summary>
        static Image Filled(Transform parent, Color color)
        {
            Transform go = Plain(parent, "Fill");
            var image = go.gameObject.AddComponent<Image>();
            image.sprite = s_Sprite;
            image.type = Image.Type.Filled;
            image.fillMethod = Image.FillMethod.Horizontal;
            image.fillOrigin = (int)Image.OriginHorizontal.Left;
            image.fillAmount = 0f;
            image.color = color;
            image.raycastTarget = false;
            StretchInside(go);
            return image;
        }

        static Text MakeText(Transform parent, string name, string value, int size, Color color, FontStyle style)
        {
            GameObject go = NewUi(name, parent);
            var text = go.AddComponent<Text>();
            text.text = value;
            text.font = s_Font;
            text.fontSize = size;
            text.color = color;
            text.fontStyle = style;
            text.alignment = TextAnchor.MiddleLeft;
            text.horizontalOverflow = HorizontalWrapMode.Overflow;
            text.verticalOverflow = VerticalWrapMode.Overflow;
            text.raycastTarget = false;

            var element = go.AddComponent<LayoutElement>();
            element.minHeight = size + 5f;
            element.preferredHeight = size + 5f;
            return text;
        }

        static void StretchInside(Transform target)
        {
            var rect = (RectTransform)target;
            rect.anchorMin = Vector2.zero;
            rect.anchorMax = Vector2.one;
            rect.offsetMin = Vector2.zero;
            rect.offsetMax = Vector2.zero;
        }

        static void Width(Transform target, float width)
        {
            LayoutElement element = Element(target);
            element.minWidth = width;
            element.preferredWidth = width;
            element.flexibleWidth = 0f;
        }

        static void Height(Transform target, float height)
        {
            LayoutElement element = Element(target);
            element.minHeight = height;
            element.preferredHeight = height;
            element.flexibleHeight = 0f;
        }

        static void Flexible(Transform target)
        {
            LayoutElement element = Element(target);
            element.flexibleWidth = 1f;
            element.flexibleHeight = 1f;
        }

        static LayoutElement Element(Transform target)
        {
            var element = target.GetComponent<LayoutElement>();
            if (element == null) element = target.gameObject.AddComponent<LayoutElement>();
            return element;
        }
    }
}
