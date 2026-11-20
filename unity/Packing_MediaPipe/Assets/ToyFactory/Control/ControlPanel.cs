// 유니티 안의 중앙 관제 화면 (계획안 7장 '중앙 관제 화면').
//
// UI Toolkit 으로 만들되 UXML·USS 자산을 쓰지 않고 코드에서 다 만든다. 그래야
//   - 씬 파일을 건드리지 않고 (CONVENTIONS 8.2 씬 충돌 방지)
//   - 자산 참조가 끊겨 화면이 안 뜨는 일이 없고
//   - 스타일시트가 빠져도 보이는 모양이 그대로다.
// 필요한 자산은 UIDocument 의 PanelSettings 하나뿐이고, 그건 에디터 메뉴가 붙여 준다.
//
// 명령은 보내지 않는다. 받아서 보여 주기만 한다.
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UIElements;

namespace ToyFactory.Control
{
    [AddComponentMenu("ToyFactory/Control Panel")]
    [RequireComponent(typeof(UIDocument))]
    public class ControlPanel : MonoBehaviour
    {
        static class Palette
        {
            public static readonly Color Paper = new Color32(0x10, 0x12, 0x14, 0xFF);
            public static readonly Color Sheet = new Color32(0x17, 0x1A, 0x1D, 0xFF);
            public static readonly Color Sunk = new Color32(0x1F, 0x23, 0x27, 0xFF);
            public static readonly Color Rule = new Color32(0x2B, 0x2F, 0x33, 0xFF);
            public static readonly Color Ink = new Color32(0xE8, 0xEA, 0xE5, 0xFF);
            public static readonly Color Ink2 = new Color32(0xB6, 0xBB, 0xB7, 0xFF);
            public static readonly Color Ink3 = new Color32(0x8E, 0x95, 0x91, 0xFF);
            public static readonly Color On = new Color32(0x0B, 0x0D, 0x0F, 0xFF);
        }

        [Tooltip("10 Hz 로 갱신한다. 0 이하면 매 프레임")]
        [SerializeField] float m_RefreshInterval = 0.1f;

        [Tooltip("상태 전이 기록을 몇 줄까지 보여 줄지")]
        [SerializeField] int m_TransitionRows = 12;

        IControlSource m_Source;
        float m_SinceRefresh;
        bool m_WarnedNoRoot;

        VisualElement m_Slab;
        Label m_SlabTitle, m_SlabCode, m_SlabExit;
        Label m_HeadDestination, m_HeadCell, m_HeadCycles, m_HeadClock;
        Label m_VoiceText, m_VoiceMeta;
        VisualElement m_Flow;

        Label m_CellBadge, m_CellLabel, m_CellExit, m_CellCause, m_CellCard, m_CellKitted, m_CellSkewered, m_CellCycles;
        VisualElement m_CellSequence;

        Label m_HandBadge, m_HandPhase, m_HandKitZone, m_HandLimoBox, m_HandCarried, m_HandEvent, m_HandEventDetail;
        VisualElement m_HandCarriedFill;

        Label m_SucBadge, m_SucStep, m_SucLabel, m_SucVacuum, m_SucRequest;
        VisualElement m_Gauges, m_Transitions, m_Topics, m_Priority;
        Label m_Operator;

        /// <summary>값을 대 주는 곳을 바꿔 끼운다. 설정하지 않으면 시연용 소스를 쓴다.</summary>
        public void SetSource(IControlSource source)
        {
            m_Source = source;
        }

        void OnEnable()
        {
            if (m_Source == null) m_Source = new DemoControlSource();
            EnsureBuilt();
        }

        void OnDisable()
        {
            m_Slab = null;
        }

        /// <summary>
        /// UIDocument 가 rootVisualElement 를 만드는 시점이 이 컴포넌트의 OnEnable 보다
        /// 늦을 수 있어서, 만들어질 때까지 매 프레임 다시 시도한다.
        /// </summary>
        void EnsureBuilt()
        {
            if (m_Slab != null) return;

            var document = GetComponent<UIDocument>();
            if (document == null) return;
            VisualElement root = document.rootVisualElement;
            if (root == null)
            {
                if (!m_WarnedNoRoot)
                {
                    m_WarnedNoRoot = true;
                    Debug.LogWarning("[ToyFactory] UIDocument 에 아직 화면이 없습니다. PanelSettings 가 붙어 있는지 확인하세요.");
                }
                return;
            }

            root.Clear();
            Build(root);
            Refresh();
        }

        void Update()
        {
            if (m_Source == null) return;
            EnsureBuilt();
            m_Source.Tick(Time.deltaTime);

            m_SinceRefresh += Time.deltaTime;
            if (m_RefreshInterval > 0f && m_SinceRefresh < m_RefreshInterval) return;
            m_SinceRefresh = 0f;
            Refresh();
        }

        // ───── 만들기 ─────

        void Build(VisualElement root)
        {
            root.style.flexGrow = 1f;
            root.style.backgroundColor = Palette.Paper;
            root.style.paddingLeft = 10f;
            root.style.paddingRight = 10f;
            root.style.paddingTop = 8f;
            root.style.paddingBottom = 8f;

            BuildHeader(root);
            BuildBand(root);

            VisualElement columns = Row(root);
            columns.style.flexGrow = 1f;
            columns.style.marginTop = 8f;

            VisualElement left = Column(columns);
            left.style.flexGrow = 1f;
            left.style.marginRight = 8f;
            BuildCellSheet(left);
            BuildHandoverSheet(left);
            BuildSuctionSheet(left);

            VisualElement right = Column(columns);
            right.style.flexGrow = 1f;
            BuildGaugeSheet(right);
            BuildTransitionSheet(right);
            BuildSystemSheet(right);
        }

        void BuildHeader(VisualElement parent)
        {
            VisualElement bar = Row(parent);
            bar.style.alignItems = Align.Center;
            bar.style.borderBottomWidth = 1f;
            bar.style.borderBottomColor = Palette.Rule;
            bar.style.paddingBottom = 6f;
            bar.style.marginBottom = 8f;

            VisualElement ident = Column(bar);
            Text(ident, "ToyFactory 셀 관제", 15, Palette.Ink, FontStyle.Bold);
            Text(ident, "키팅·꼬챙이 물류 로봇 · Unity 시뮬레이션 · 보기 전용", 10, Palette.Ink3);

            VisualElement spacer = new VisualElement();
            spacer.style.flexGrow = 1f;
            bar.Add(spacer);

            m_HeadDestination = Readout(bar, "LIMO 목적지");
            m_HeadCell = Readout(bar, "셀 상태");
            m_HeadCycles = Readout(bar, "완성 사이클");
            m_HeadClock = Readout(bar, "경과");
        }

        Label Readout(VisualElement parent, string label)
        {
            VisualElement box = Column(parent);
            box.style.marginLeft = 16f;
            box.style.minWidth = 92f;
            Text(box, label, 10, Palette.Ink3);
            return Text(box, "—", 15, Palette.Ink, FontStyle.Bold);
        }

        void BuildBand(VisualElement parent)
        {
            VisualElement band = Row(parent);

            m_Slab = Column(band);
            m_Slab.style.width = 240f;
            m_Slab.style.paddingLeft = 12f;
            m_Slab.style.paddingRight = 12f;
            m_Slab.style.paddingTop = 10f;
            m_Slab.style.paddingBottom = 10f;
            Text(m_Slab, "LIMO 상태", 10, Palette.On);
            m_SlabTitle = Text(m_Slab, "—", 22, Palette.On, FontStyle.Bold);
            m_SlabCode = Text(m_Slab, "—", 10, Palette.On);
            m_SlabExit = Text(m_Slab, "—", 9, Palette.On);
            m_SlabExit.style.whiteSpace = WhiteSpace.Normal;

            m_Flow = Row(band);
            m_Flow.style.flexGrow = 1f;
            m_Flow.style.marginLeft = 8f;
            m_Flow.style.marginRight = 8f;

            VisualElement voice = Column(band);
            voice.style.width = 230f;
            voice.style.justifyContent = Justify.Center;
            voice.style.borderLeftWidth = 1f;
            voice.style.borderLeftColor = Palette.Rule;
            voice.style.paddingLeft = 10f;
            m_VoiceText = Text(voice, "음성 안내 없음", 13, Palette.Ink3, FontStyle.Bold);
            m_VoiceText.style.whiteSpace = WhiteSpace.Normal;
            m_VoiceMeta = Text(voice, "/voice_event", 9, Palette.Ink3);
        }

        void BuildCellSheet(VisualElement parent)
        {
            VisualElement sheet = Sheet(parent, "셀 작업", "/cell_status · FR5", out m_CellBadge);
            m_CellLabel = Text(sheet, "—", 14, Palette.Ink, FontStyle.Bold);
            m_CellExit = Text(sheet, "—", 9, Palette.Ink3);
            m_CellExit.style.whiteSpace = WhiteSpace.Normal;
            m_CellCause = KeyValue(sheet, "원인 코드");
            m_CellCard = KeyValue(sheet, "주문 카드");
            m_CellKitted = KeyValue(sheet, "담은 재료");
            m_CellSkewered = KeyValue(sheet, "꽂은 개수");
            m_CellSequence = Column(sheet);
            m_CellSequence.style.marginTop = 4f;
            m_CellCycles = KeyValue(sheet, "완성 사이클");
        }

        void BuildHandoverSheet(VisualElement parent)
        {
            VisualElement sheet = Sheet(parent, "전달 감지", "/kit_event · PC 3 웹캠", out m_HandBadge);
            m_HandPhase = Text(sheet, "—", 13, Palette.Ink, FontStyle.Bold);
            m_HandPhase.style.whiteSpace = WhiteSpace.Normal;
            m_HandKitZone = KeyValue(sheet, "키트박스 구역의 박스");
            m_HandLimoBox = KeyValue(sheet, "LIMO 적재함의 박스");
            m_HandCarried = KeyValue(sheet, "쥔 뒤 경과 (제한 5.0 s)");

            VisualElement track = new VisualElement();
            track.style.height = 5f;
            track.style.backgroundColor = Palette.Sunk;
            track.style.marginTop = 3f;
            track.style.marginBottom = 4f;
            m_HandCarriedFill = new VisualElement();
            m_HandCarriedFill.style.height = 5f;
            m_HandCarriedFill.style.width = Length.Percent(0f);
            m_HandCarriedFill.style.backgroundColor = ControlVocabulary.ToneColor(Tone.Wait);
            track.Add(m_HandCarriedFill);
            sheet.Add(track);

            m_HandEvent = Text(sheet, "아직 발행된 /kit_event 가 없습니다", 11, Palette.Ink3, FontStyle.Bold);
            m_HandEventDetail = Text(sheet, "", 10, Palette.Ink3);
            m_HandEventDetail.style.whiteSpace = WhiteSpace.Normal;
        }

        void BuildSuctionSheet(VisualElement parent)
        {
            VisualElement sheet = Sheet(parent, "흡착 하역", "/suction_status · MoveIt 2", out m_SucBadge);
            m_SucLabel = Text(sheet, "—", 13, Palette.Ink, FontStyle.Bold);
            m_SucStep = KeyValue(sheet, "단계");
            m_SucVacuum = KeyValue(sheet, "진공 압력");
            m_SucRequest = KeyValue(sheet, "요청 번호");
        }

        void BuildGaugeSheet(VisualElement parent)
        {
            VisualElement sheet = Sheet(parent, "주행·인식 지표", "/robot_status · /perception_stats", out _);
            m_Gauges = Row(sheet);
            m_Gauges.style.flexWrap = Wrap.Wrap;
        }

        void BuildTransitionSheet(VisualElement parent)
        {
            VisualElement sheet = Sheet(parent, "상태 전이", "/state_event · /cell_status", out _);
            m_Transitions = Column(sheet);
        }

        void BuildSystemSheet(VisualElement parent)
        {
            VisualElement sheet = Sheet(parent, "입력 토픽 · 우선순위", "끊김 기준은 계획안 9장", out _);
            VisualElement cols = Row(sheet);

            VisualElement left = Column(cols);
            left.style.flexGrow = 1f;
            left.style.marginRight = 8f;
            m_Topics = Column(left);

            VisualElement right = Column(cols);
            right.style.flexGrow = 1f;
            m_Priority = Column(right);

            Text(sheet, "운영자 입력 /operator_command", 10, Palette.Ink3).style.marginTop = 6f;
            m_Operator = Text(sheet, "—", 12, Palette.Ink, FontStyle.Bold);
        }

        // ───── 갱신 ─────

        void Refresh()
        {
            if (m_Source == null || m_Slab == null) return;
            ControlSnapshot s = m_Source.Snapshot;

            StateInfo limo = ControlVocabulary.Info(s.Limo);
            Color limoColor = ControlVocabulary.ToneColor(limo.Tone);
            m_Slab.style.backgroundColor = limoColor;
            m_SlabTitle.text = limo.Label;
            m_SlabCode.text = limo.Code + " · " + s.LimoCause;
            m_SlabExit.text = limo.Exit;

            m_HeadDestination.text = s.DestinationText;
            m_HeadCell.text = ControlVocabulary.Info(s.Cell).Code;
            m_HeadCycles.text = s.Cycles.ToString();
            m_HeadClock.text = ControlSnapshot.FormatClock(s.Clock);

            RefreshVoice(s);
            RefreshFlow(s, limoColor);
            RefreshCell(s);
            RefreshHandover(s);
            RefreshSuction(s);
            RefreshGauges(s);
            RefreshTransitions(s);
            RefreshTopics(s);
            RefreshPriority(s, limoColor);

            m_Operator.text = ControlVocabulary.Code(s.Operator) + (s.EstopLatched ? " · estop_latched" : "");
            m_Operator.style.color = s.Operator == OperatorAction.Stop
                ? ControlVocabulary.ToneColor(Tone.Fault)
                : s.Operator == OperatorAction.Resume ? ControlVocabulary.ToneColor(Tone.Go) : Palette.Ink2;
        }

        void RefreshVoice(ControlSnapshot s)
        {
            if (s.Voice == VoiceCode.None)
            {
                m_VoiceText.text = "음성 안내 없음";
                m_VoiceText.style.color = Palette.Ink3;
                m_VoiceMeta.text = "/voice_event · 같은 안내는 5초 안에 반복하지 않음";
                return;
            }
            m_VoiceText.text = "“" + ControlVocabulary.VoiceText(s.Voice) + "”";
            m_VoiceText.style.color = ControlVocabulary.ToneColor(ControlVocabulary.VoiceTone(s.Voice));
            m_VoiceMeta.text = ControlVocabulary.Code(s.Voice) + " · " + ControlSnapshot.FormatClock(s.VoiceAt);
        }

        void RefreshFlow(ControlSnapshot s, Color accent)
        {
            m_Flow.Clear();
            for (int i = 0; i < s.Flow.Count; i++)
            {
                FlowStepState step = s.Flow[i];
                VisualElement cell = Column(m_Flow);
                cell.style.flexGrow = 1f;
                cell.style.flexBasis = Length.Percent(0f);
                cell.style.marginRight = 4f;

                VisualElement bar = new VisualElement();
                bar.style.height = 3f;
                bar.style.backgroundColor = step.Done ? Palette.Ink2 : Palette.Rule;
                bar.style.marginBottom = 4f;
                if (step.Active)
                {
                    VisualElement fill = new VisualElement();
                    fill.style.height = 3f;
                    fill.style.width = Length.Percent(Mathf.Clamp01(step.Progress) * 100f);
                    fill.style.backgroundColor = accent;
                    bar.Add(fill);
                }
                cell.Add(bar);

                Label title = Text(cell, step.Title + (step.ByHuman ? "  (사람)" : ""), 11,
                    step.Active ? accent : step.Done ? Palette.Ink2 : Palette.Ink3, FontStyle.Bold);
                title.style.whiteSpace = WhiteSpace.Normal;
                Label sub = Text(cell, step.Subtitle, 9, Palette.Ink3);
                sub.style.whiteSpace = WhiteSpace.Normal;
            }
        }

        void RefreshCell(ControlSnapshot s)
        {
            StateInfo info = ControlVocabulary.Info(s.Cell);
            Badge(m_CellBadge, info.Code, info.Tone);
            m_CellLabel.text = info.Label;
            m_CellExit.text = info.Exit;
            m_CellCause.text = s.CellCause;
            m_CellCard.text = s.CardId;
            m_CellKitted.text = s.Kitted.Count + " / " + s.Sequence.Count;
            m_CellSkewered.text = s.Skewered + " / " + s.Sequence.Count;
            m_CellCycles.text = s.Cycles.ToString();

            m_CellSequence.Clear();
            for (int i = 0; i < s.Sequence.Count; i++)
            {
                bool done = i < s.Skewered;
                VisualElement row = Row(m_CellSequence);
                row.style.justifyContent = Justify.SpaceBetween;
                Text(row, (i + 1) + ". " + s.Sequence[i], 10,
                    done ? ControlVocabulary.ToneColor(Tone.Go) : Palette.Ink3,
                    done ? FontStyle.Bold : FontStyle.Normal);
            }
        }

        void RefreshHandover(ControlSnapshot s)
        {
            Tone tone = s.HandoverPhase == "CANCELLED" ? Tone.Fault
                : s.HandoverPhase == "RELEASED" ? Tone.Go
                : s.HandoverEnabled ? Tone.Wait : Tone.Hold;
            Badge(m_HandBadge, s.HandoverPhase, tone);
            m_HandPhase.text = s.HandoverPhaseText;
            m_HandKitZone.text = s.BoxInKitZone ? "있음" : "없음";
            m_HandLimoBox.text = s.BoxOnLimo ? "있음" : "없음";
            m_HandCarried.text = s.Carried.ToString("0.0") + " s";
            m_HandCarriedFill.style.width = Length.Percent(
                s.CarryLimit <= 0f ? 0f : Mathf.Clamp01(s.Carried / s.CarryLimit) * 100f);

            if (s.LastKitEvent == KitEventCode.None)
            {
                m_HandEvent.text = "아직 발행된 /kit_event 가 없습니다";
                m_HandEvent.style.color = Palette.Ink3;
                m_HandEventDetail.text = "";
                return;
            }
            bool handed = s.LastKitEvent == KitEventCode.HandedOver;
            m_HandEvent.text = handed
                ? "HANDED_OVER"
                : "CANCELLED(" + ControlVocabulary.Code(s.LastCancelReason) + ")";
            m_HandEvent.style.color = ControlVocabulary.ToneColor(handed ? Tone.Go : Tone.Fault);
            m_HandEventDetail.text = (handed
                ? "LIMO 가 2초 뒤 출발합니다"
                : ControlVocabulary.CancelReasonText(s.LastCancelReason))
                + " · " + ControlSnapshot.FormatClock(s.LastKitEventAt);
        }

        void RefreshSuction(ControlSnapshot s)
        {
            Tone tone = s.Suction == SuctionStatusCode.Failed ? Tone.Fault
                : s.Suction == SuctionStatusCode.Idle ? Tone.Hold : Tone.Go;
            string code = ControlVocabulary.Code(s.Suction);
            if (!string.IsNullOrEmpty(s.SuctionFailReason)) code += " · " + s.SuctionFailReason;
            Badge(m_SucBadge, code, tone);
            m_SucLabel.text = s.SuctionLabel;
            m_SucStep.text = ControlVocabulary.Code(s.SuctionStep);
            m_SucVacuum.text = s.VacuumKpa.ToString("0.0") + " kPa";
            m_SucRequest.text = s.SuctionRequestId;
        }

        void RefreshGauges(ControlSnapshot s)
        {
            m_Gauges.Clear();
            for (int i = 0; i < s.Gauges.Count; i++)
            {
                Gauge g = s.Gauges[i];
                VisualElement cell = Column(m_Gauges);
                cell.style.width = Length.Percent(33f);
                cell.style.paddingRight = 6f;
                cell.style.marginBottom = 4f;
                Text(cell, g.Label, 9, Palette.Ink3);
                Text(cell, g.Value.ToString("0.00") + " " + g.Unit, 15,
                    g.Warn ? ControlVocabulary.ToneColor(Tone.Fault) : Palette.Ink, FontStyle.Bold);
                Label crit = Text(cell, g.Criterion, 8, Palette.Ink3);
                crit.style.whiteSpace = WhiteSpace.Normal;
            }
        }

        void RefreshTransitions(ControlSnapshot s)
        {
            m_Transitions.Clear();
            int rows = Mathf.Min(m_TransitionRows, s.Transitions.Count);
            if (rows == 0)
            {
                Text(m_Transitions, "00:00.0  LIMO  IDLE  BOOT", 10, Palette.Ink3);
                return;
            }
            for (int i = 0; i < rows; i++)
            {
                StateTransition t = s.Transitions[i];
                VisualElement row = Row(m_Transitions);
                row.style.marginBottom = 1f;
                Text(row, t.Clock, 10, Palette.Ink3).style.width = 56f;
                Text(row, t.Track, 9, Palette.Ink3).style.width = 36f;
                Label change = Text(row, t.From + " → " + t.To, 10, Palette.Ink2);
                change.style.flexGrow = 1f;
                Text(row, t.Cause, 10, Palette.Ink3).style.width = 120f;
                string say = t.Voice != VoiceCode.None
                    ? "“" + ControlVocabulary.VoiceText(t.Voice) + "”"
                    : t.Note;
                if (!string.IsNullOrEmpty(say))
                {
                    Text(row, say, 9, Palette.Ink3).style.width = 180f;
                }
            }
        }

        void RefreshTopics(ControlSnapshot s)
        {
            m_Topics.Clear();
            Text(m_Topics, "입력 토픽", 10, Palette.Ink3, FontStyle.Bold);
            for (int i = 0; i < s.Topics.Count; i++)
            {
                TopicHealth t = s.Topics[i];
                VisualElement row = Row(m_Topics);
                row.style.justifyContent = Justify.SpaceBetween;
                Label name = Text(row, t.Name, 10, Palette.Ink2);
                name.style.flexGrow = 1f;
                Text(row, t.Age.ToString("0.00") + " / " + t.Limit.ToString("0.0") + " s", 9, Palette.Ink3);
                Text(row, t.Label, 9, ControlVocabulary.ToneColor(t.Tone), FontStyle.Bold).style.width = 34f;
            }
        }

        void RefreshPriority(ControlSnapshot s, Color accent)
        {
            m_Priority.Clear();
            Text(m_Priority, "우선순위 (지금 이기는 규칙)", 10, Palette.Ink3, FontStyle.Bold);
            PriorityKey active = s.Priority;
            for (int i = 0; i < ControlVocabulary.Priorities.Length; i++)
            {
                var rule = ControlVocabulary.Priorities[i];
                bool on = rule.Key == active;
                VisualElement row = Row(m_Priority);
                row.style.justifyContent = Justify.SpaceBetween;
                Text(row, (i + 1) + ". " + rule.Label, 10, on ? accent : Palette.Ink3,
                    on ? FontStyle.Bold : FontStyle.Normal).style.flexGrow = 1f;
                Text(row, rule.Scope, 9, Palette.Ink3);
            }
        }

        // ───── 만들기 도우미 ─────

        static VisualElement Row(VisualElement parent)
        {
            var e = new VisualElement();
            e.style.flexDirection = FlexDirection.Row;
            parent.Add(e);
            return e;
        }

        static VisualElement Column(VisualElement parent)
        {
            var e = new VisualElement();
            e.style.flexDirection = FlexDirection.Column;
            parent.Add(e);
            return e;
        }

        static Label Text(VisualElement parent, string text, int size, Color color, FontStyle style = FontStyle.Normal)
        {
            var label = new Label(text);
            label.style.fontSize = size;
            label.style.color = color;
            label.style.unityFontStyleAndWeight = style;
            label.style.whiteSpace = WhiteSpace.NoWrap;
            parent.Add(label);
            return label;
        }

        VisualElement Sheet(VisualElement parent, string title, string meta, out Label badge)
        {
            VisualElement sheet = Column(parent);
            sheet.style.backgroundColor = Palette.Sheet;
            sheet.style.borderTopWidth = 1f;
            sheet.style.borderBottomWidth = 1f;
            sheet.style.borderLeftWidth = 1f;
            sheet.style.borderRightWidth = 1f;
            sheet.style.borderTopColor = Palette.Rule;
            sheet.style.borderBottomColor = Palette.Rule;
            sheet.style.borderLeftColor = Palette.Rule;
            sheet.style.borderRightColor = Palette.Rule;
            sheet.style.paddingLeft = 10f;
            sheet.style.paddingRight = 10f;
            sheet.style.paddingTop = 8f;
            sheet.style.paddingBottom = 8f;
            sheet.style.marginBottom = 8f;

            VisualElement head = Row(sheet);
            head.style.justifyContent = Justify.SpaceBetween;
            head.style.alignItems = Align.Center;
            head.style.marginBottom = 4f;

            VisualElement titles = Row(head);
            titles.style.alignItems = Align.Center;
            Text(titles, title, 12, Palette.Ink, FontStyle.Bold).style.marginRight = 6f;
            Text(titles, meta, 9, Palette.Ink3);

            badge = Text(head, "", 10, Palette.Ink3, FontStyle.Bold);
            return sheet;
        }

        Label KeyValue(VisualElement parent, string key)
        {
            VisualElement row = Row(parent);
            row.style.justifyContent = Justify.SpaceBetween;
            Text(row, key, 10, Palette.Ink3);
            return Text(row, "—", 10, Palette.Ink);
        }

        static void Badge(Label badge, string text, Tone tone)
        {
            if (badge == null) return;
            badge.text = text;
            badge.style.color = ControlVocabulary.ToneColor(tone);
        }
    }
}
