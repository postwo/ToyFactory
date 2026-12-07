// 유니티 안의 중앙 관제 화면 (계획안 7장) — uGUI Canvas 판.
//
// 화면을 코드로 그리지 않고, 씬에 놓인 Text·Image 를 Inspector 참조로 받아 값만 채운다.
// 그래서 배치·색·글꼴은 에디터에서 직접 만지면 되고, 이 스크립트는 건드릴 필요가 없다.
// 계층은 메뉴 'ToyFactory → 관제 화면 올리기' 가 한 번에 만들어 참조까지 연결해 준다.
//
// 한글 글꼴: 프로젝트에 폰트 에셋이 없으면 Awake 에서 OS 한글 글꼴을 찾아 붙인다.
// 에디터에서 재생 전에도 한글을 보려면 Font 칸에 한글 폰트 에셋을 넣으면 된다.
using System.Collections.Generic;
using System.Text;
using UnityEngine;
using UnityEngine.UI;

namespace ToyFactory.Control
{
    /// <summary>작업 흐름 한 칸에 연결된 화면 요소</summary>
    [System.Serializable]
    public class FlowStepUi
    {
        public Text Title;
        public Text Subtitle;
        /// <summary>Image Type 을 Filled 로 둔 진행 막대</summary>
        public Image Fill;
    }

    /// <summary>관제 화면이 값을 써 넣는 곳. 에디터에서 직접 다시 연결해도 된다.</summary>
    [System.Serializable]
    public class ControlPanelRefs
    {
        [Header("머리줄")]
        public Text HeadDestination;
        public Text HeadCell;
        public Text HeadCycles;
        public Text HeadClock;

        [Header("상태 띠")]
        public Image SlabBackground;
        public Text SlabTitle;
        public Text SlabCode;
        public Text SlabExit;
        public Text VoiceText;
        public Text VoiceMeta;
        public FlowStepUi[] FlowSteps = new FlowStepUi[0];

        [Header("셀 작업")]
        public Text CellBadge;
        public Text CellLabel;
        public Text CellExit;
        public Text CellCause;
        public Text CellCard;
        public Text CellKitted;
        public Text CellSkewered;
        public Text CellSequence;
        public Text CellCycles;

        [Header("전달 감지")]
        public Text HandBadge;
        public Text HandPhase;
        public Text HandKitZone;
        public Text HandLimoBox;
        public Text HandCarried;
        public Image HandCarriedFill;
        public Text HandEvent;

        [Header("흡착 하역")]
        public Text SucBadge;
        public Text SucLabel;
        public Text SucStep;
        public Text SucVacuum;
        public Text SucRequest;

        [Header("지표·기록")]
        public Text Gauges;
        public Text Transitions;
        public Text Topics;
        public Text Priority;
        public Text Operator;
    }

    [AddComponentMenu("ToyFactory/Control Panel (uGUI)")]
    public class ControlPanelUgui : MonoBehaviour
    {
        [SerializeField] ControlPanelRefs m_Refs = new ControlPanelRefs();

        [Tooltip("비워 두면 OS 에 깔린 한글 글꼴을 찾아 씁니다")]
        [SerializeField] Font m_Font;

        [Tooltip("10 Hz 로 갱신합니다. 0 이하면 매 프레임")]
        [SerializeField] float m_RefreshInterval = 0.1f;

        [Tooltip("상태 전이를 몇 줄까지 보여 줄지")]
        [SerializeField] int m_TransitionRows = 10;

        static readonly string[] k_KoreanFonts =
        {
            "Malgun Gothic", "맑은 고딕", "NanumGothic", "나눔고딕", "Noto Sans KR", "Gulim", "Dotum", "Batang"
        };

        readonly StringBuilder m_Builder = new StringBuilder();
        IControlSource m_Source;
        float m_SinceRefresh;

        /// <summary>에디터 도구가 계층을 만들며 채운다. 사람이 Inspector 에서 바꿔도 된다.</summary>
        public ControlPanelRefs Refs { get { return m_Refs; } }

        /// <summary>버튼이 쓰는 가짜 입력 길. 시연 소스가 아니면 null 일 수 있다.</summary>
        public IControlCommands Commands { get { return m_Source as IControlCommands; } }

        public void SetSource(IControlSource source)
        {
            m_Source = source;
        }

        void Awake()
        {
            if (m_Source == null) m_Source = new DemoControlSource();
            ApplyFont();
        }

        void Update()
        {
            if (m_Source == null) return;
            m_Source.Tick(Time.deltaTime);

            m_SinceRefresh += Time.deltaTime;
            if (m_RefreshInterval > 0f && m_SinceRefresh < m_RefreshInterval) return;
            m_SinceRefresh = 0f;
            Refresh(m_Source.Snapshot);
        }

        // ───── 글꼴 ─────

        void ApplyFont()
        {
            Font font = m_Font;
            if (font == null) font = FindKoreanFont();
            if (font == null) return;

            Text[] texts = GetComponentsInChildren<Text>(true);
            for (int i = 0; i < texts.Length; i++)
            {
                if (texts[i] != null) texts[i].font = font;
            }
        }

        static Font FindKoreanFont()
        {
            string[] installed = Font.GetOSInstalledFontNames();
            if (installed == null) return null;

            for (int want = 0; want < k_KoreanFonts.Length; want++)
            {
                for (int i = 0; i < installed.Length; i++)
                {
                    if (string.Equals(installed[i], k_KoreanFonts[want],
                            System.StringComparison.OrdinalIgnoreCase))
                    {
                        return Font.CreateDynamicFontFromOSFont(installed[i], 14);
                    }
                }
            }
            Debug.LogWarning("[ToyFactory] 한글 글꼴을 찾지 못했습니다. " +
                "관제 화면의 Font 칸에 한글 폰트 에셋을 넣어 주세요.");
            return null;
        }

        // ───── 갱신 ─────

        void Refresh(ControlSnapshot s)
        {
            StateInfo limo = ControlVocabulary.Info(s.Limo);
            Color accent = ControlVocabulary.ToneColor(limo.Tone);

            Set(m_Refs.HeadDestination, s.DestinationText);
            Set(m_Refs.HeadCell, ControlVocabulary.Info(s.Cell).Code);
            Set(m_Refs.HeadCycles, s.Cycles.ToString());
            Set(m_Refs.HeadClock, ControlSnapshot.FormatClock(s.Clock));

            if (m_Refs.SlabBackground != null) m_Refs.SlabBackground.color = accent;
            Set(m_Refs.SlabTitle, limo.Label);
            Set(m_Refs.SlabCode, limo.Code + " · " + s.LimoCause);
            Set(m_Refs.SlabExit, limo.Exit);

            RefreshVoice(s);
            RefreshFlow(s, accent);
            RefreshCell(s);
            RefreshHandover(s);
            RefreshSuction(s);
            RefreshGauges(s);
            RefreshTransitions(s);
            RefreshTopics(s);
            RefreshPriority(s, accent);

            Set(m_Refs.Operator, ControlVocabulary.Code(s.Operator) + (s.EstopLatched ? "  estop_latched" : ""));
            Tint(m_Refs.Operator, s.Operator == OperatorAction.Stop ? Tone.Fault
                : s.Operator == OperatorAction.Resume ? Tone.Go : Tone.Hold);
        }

        void RefreshVoice(ControlSnapshot s)
        {
            if (s.Voice == VoiceCode.None)
            {
                Set(m_Refs.VoiceText, "음성 안내 없음");
                Tint(m_Refs.VoiceText, Tone.Hold);
                Set(m_Refs.VoiceMeta, "/voice_event · 같은 안내는 5초 안에 반복하지 않음");
                return;
            }
            Set(m_Refs.VoiceText, "“" + ControlVocabulary.VoiceText(s.Voice) + "”");
            Tint(m_Refs.VoiceText, ControlVocabulary.VoiceTone(s.Voice));
            Set(m_Refs.VoiceMeta, ControlVocabulary.Code(s.Voice) + " · " + ControlSnapshot.FormatClock(s.VoiceAt));
        }

        void RefreshFlow(ControlSnapshot s, Color accent)
        {
            FlowStepUi[] ui = m_Refs.FlowSteps;
            if (ui == null) return;

            int count = Mathf.Min(ui.Length, s.Flow.Count);
            for (int i = 0; i < count; i++)
            {
                FlowStepState step = s.Flow[i];
                FlowStepUi slot = ui[i];
                if (slot == null) continue;

                Set(slot.Title, step.Title + (step.ByHuman ? "  (사람)" : ""));
                Set(slot.Subtitle, step.Subtitle);
                if (slot.Title != null)
                {
                    slot.Title.color = step.Active ? accent
                        : step.Done ? new Color(0.71f, 0.73f, 0.72f) : new Color(0.56f, 0.58f, 0.57f);
                }
                if (slot.Fill != null)
                {
                    slot.Fill.fillAmount = step.Active ? Mathf.Clamp01(step.Progress) : step.Done ? 1f : 0f;
                    slot.Fill.color = step.Active ? accent : new Color(0.45f, 0.47f, 0.46f);
                }
            }
        }

        void RefreshCell(ControlSnapshot s)
        {
            StateInfo info = ControlVocabulary.Info(s.Cell);
            Set(m_Refs.CellBadge, info.Code);
            Tint(m_Refs.CellBadge, info.Tone);
            Set(m_Refs.CellLabel, info.Label);
            Set(m_Refs.CellExit, info.Exit);
            Set(m_Refs.CellCause, s.CellCause);
            Set(m_Refs.CellCard, s.CardId);
            Set(m_Refs.CellKitted, s.Kitted.Count + " / " + s.Sequence.Count);
            Set(m_Refs.CellSkewered, s.Skewered + " / " + s.Sequence.Count);
            Set(m_Refs.CellCycles, s.Cycles.ToString());

            m_Builder.Length = 0;
            for (int i = 0; i < s.Sequence.Count; i++)
            {
                if (i > 0) m_Builder.Append('\n');
                m_Builder.Append(i < s.Skewered ? "● " : "○ ");
                m_Builder.Append(i + 1).Append(". ").Append(s.Sequence[i]);
            }
            Set(m_Refs.CellSequence, m_Builder.ToString());
        }

        void RefreshHandover(ControlSnapshot s)
        {
            Tone tone = s.HandoverPhase == "CANCELLED" ? Tone.Fault
                : s.HandoverPhase == "RELEASED" ? Tone.Go
                : s.HandoverEnabled ? Tone.Wait : Tone.Hold;

            Set(m_Refs.HandBadge, s.HandoverPhase);
            Tint(m_Refs.HandBadge, tone);
            Set(m_Refs.HandPhase, s.HandoverPhaseText);
            Set(m_Refs.HandKitZone, s.BoxInKitZone ? "있음" : "없음");
            Set(m_Refs.HandLimoBox, s.BoxOnLimo ? "있음" : "없음");
            Set(m_Refs.HandCarried, s.Carried.ToString("0.0") + " / " + s.CarryLimit.ToString("0.0") + " s");

            if (m_Refs.HandCarriedFill != null)
            {
                m_Refs.HandCarriedFill.fillAmount =
                    s.CarryLimit <= 0f ? 0f : Mathf.Clamp01(s.Carried / s.CarryLimit);
            }

            if (s.LastKitEvent == KitEventCode.None)
            {
                Set(m_Refs.HandEvent, "아직 발행된 /kit_event 가 없습니다");
                Tint(m_Refs.HandEvent, Tone.Hold);
                return;
            }
            bool handed = s.LastKitEvent == KitEventCode.HandedOver;
            string detail = handed
                ? "LIMO 가 2초 뒤 출발합니다"
                : ControlVocabulary.CancelReasonText(s.LastCancelReason);
            Set(m_Refs.HandEvent, (handed
                    ? "HANDED_OVER"
                    : "CANCELLED(" + ControlVocabulary.Code(s.LastCancelReason) + ")")
                + "  " + detail + "  " + ControlSnapshot.FormatClock(s.LastKitEventAt));
            Tint(m_Refs.HandEvent, handed ? Tone.Go : Tone.Fault);
        }

        void RefreshSuction(ControlSnapshot s)
        {
            Tone tone = s.Suction == SuctionStatusCode.Failed ? Tone.Fault
                : s.Suction == SuctionStatusCode.Idle ? Tone.Hold : Tone.Go;
            string code = ControlVocabulary.Code(s.Suction);
            if (!string.IsNullOrEmpty(s.SuctionFailReason)) code += " · " + s.SuctionFailReason;

            Set(m_Refs.SucBadge, code);
            Tint(m_Refs.SucBadge, tone);
            Set(m_Refs.SucLabel, s.SuctionLabel);
            Set(m_Refs.SucStep, ControlVocabulary.Code(s.SuctionStep));
            Set(m_Refs.SucVacuum, s.VacuumKpa.ToString("0.0") + " kPa");
            Set(m_Refs.SucRequest, s.SuctionRequestId);
        }

        void RefreshGauges(ControlSnapshot s)
        {
            m_Builder.Length = 0;
            for (int i = 0; i < s.Gauges.Count; i++)
            {
                Gauge g = s.Gauges[i];
                if (i > 0) m_Builder.Append('\n');
                m_Builder.Append(g.Label).Append("  ")
                    .Append(g.Value.ToString("0.00")).Append(' ').Append(g.Unit)
                    .Append("   ").Append(g.Criterion);
            }
            Set(m_Refs.Gauges, m_Builder.ToString());
        }

        void RefreshTransitions(ControlSnapshot s)
        {
            m_Builder.Length = 0;
            List<StateTransition> list = s.Transitions;
            if (list.Count == 0)
            {
                Set(m_Refs.Transitions, "00:00.0  LIMO  IDLE  BOOT");
                return;
            }
            int rows = Mathf.Min(m_TransitionRows, list.Count);
            for (int i = 0; i < rows; i++)
            {
                StateTransition t = list[i];
                if (i > 0) m_Builder.Append('\n');
                m_Builder.Append(t.Clock).Append("  ").Append(t.Track).Append("  ")
                    .Append(t.From).Append(" → ").Append(t.To).Append("  ").Append(t.Cause);
                if (t.Voice != VoiceCode.None)
                {
                    m_Builder.Append("  “").Append(ControlVocabulary.VoiceText(t.Voice)).Append('”');
                }
                else if (!string.IsNullOrEmpty(t.Note))
                {
                    m_Builder.Append("  ").Append(t.Note);
                }
            }
            Set(m_Refs.Transitions, m_Builder.ToString());
        }

        void RefreshTopics(ControlSnapshot s)
        {
            m_Builder.Length = 0;
            for (int i = 0; i < s.Topics.Count; i++)
            {
                TopicHealth t = s.Topics[i];
                if (i > 0) m_Builder.Append('\n');
                m_Builder.Append(t.Name).Append("   ")
                    .Append(t.Age.ToString("0.00")).Append(" / ").Append(t.Limit.ToString("0.0")).Append(" s   ")
                    .Append(t.Label);
            }
            Set(m_Refs.Topics, m_Builder.ToString());
        }

        void RefreshPriority(ControlSnapshot s, Color accent)
        {
            PriorityKey active = s.Priority;
            m_Builder.Length = 0;
            for (int i = 0; i < ControlVocabulary.Priorities.Length; i++)
            {
                var rule = ControlVocabulary.Priorities[i];
                if (i > 0) m_Builder.Append('\n');
                m_Builder.Append(rule.Key == active ? "▶ " : "   ")
                    .Append(i + 1).Append(". ").Append(rule.Label)
                    .Append("   ").Append(rule.Scope);
            }
            Set(m_Refs.Priority, m_Builder.ToString());
            if (m_Refs.Priority != null) m_Refs.Priority.color = accent;
        }

        // ───── 도우미 ─────

        static void Set(Text text, string value)
        {
            if (text != null) text.text = value;
        }

        static void Tint(Text text, Tone tone)
        {
            if (text != null) text.color = ControlVocabulary.ToneColor(tone);
        }
    }
}
