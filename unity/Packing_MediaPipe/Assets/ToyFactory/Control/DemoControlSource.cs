// 시연용 관제 데이터: 계획안 1장 작업 흐름 한 사이클을 되풀이한다.
// 사람 감지(S15), 전달 오인식 거르기(S5), 흡착 재시도(S7)를 섞어 재생한다.
//
// 적재 감지 노드가 /kit_event 를 발행하기 시작하고 limo_msgs·cell_msgs 가 생기면,
// IControlSource 를 구현한 ROS 소스로 갈아 끼우면 화면은 그대로 쓴다.
using System.Collections.Generic;
using UnityEngine;

namespace ToyFactory.Control
{
    public class DemoControlSource : IControlSource, IControlCommands
    {
        enum Phase
        {
            Kitting, Packing, KitReady, Handover, HandoverCancel,
            DepartWait, GoDown1, PersonStop, GoDown2,
            UnloadFail, Unload, ReturnWait,
            GoBack1, GoBack2, GoBack3, Skewer, CellDone
        }

        enum SuctionProgram { None, Unload, Fail }

        struct PhaseSpec
        {
            public LimoState Limo;
            public CellState Cell;
            public float Duration;
            public float From;
            public float To;
            public int Destination;
            public SuctionProgram Suction;
            public bool Person;
            /// <summary>작업 흐름에서 켜질 칸. -1 이면 없음</summary>
            public int LimoStep;
            public int CellStep;
        }

        const int TransitionCapacity = 30;
        const float VoiceHoldSeconds = 6f;
        const float PickupAt = 0.4f;
        const float ReleaseAt = 0.75f;
        const float SuctionFailAt = 0.5f;

        static readonly string[] s_FlowTitles =
        {
            "키팅", "패킹", "전달", "주행·도착", "흡착 하역", "복귀", "카드·재료 인식", "꼬챙이 꽂기"
        };

        static readonly string[] s_FlowSubtitles =
        {
            "FR5 가 카드대로 재료 담기", "뚜껑 덮고 뎁스로 확인", "LIMO 적재함에 올리기",
            "PID 라인 주행 · 2번 마커", "뚜껑 열고 재료 쏟기", "하역 2초 뒤 1번 마커로",
            "뎁스 카메라로 순서·위치", "카드 순서대로 하나씩"
        };

        static readonly string[][] s_Cards =
        {
            new[] { "RED_CUBE", "YELLOW_BALL", "GREEN_CYL" },
            new[] { "BLUE_CUBE", "RED_CUBE", "ORANGE_BALL", "GREEN_CYL" },
            new[] { "GREEN_CYL", "BLUE_CUBE", "YELLOW_BALL" },
        };

        static readonly string[] s_CardIds = { "CARD_02", "CARD_05", "CARD_01" };

        static readonly (string Name, string Description, float Limit, float BaseAge)[] s_Topics =
        {
            ("/operator_command", "운영자 입력 노드 · 5 Hz", 2.5f, 0.2f),
            ("/detections", "PC 3 YOLO · 10 Hz", 1.5f, 0.09f),
            ("/line_error", "라인 검출 · 15 fps", 0.5f, 0.06f),
            ("/station", "ArUco 스테이션 · 15 fps", 0.5f, 0.06f),
            ("/suction_status", "흡착 제어 · 5 Hz", 2.0f, 0.17f),
            ("/fr5_status", "FR5 제어 · 5 Hz", 2.0f, 0.17f),
            ("/perception_stats", "뎁스·전달 감지 · 1 Hz", 1.0f, 0.4f),
        };

        readonly Dictionary<Phase, PhaseSpec> m_Phases;
        readonly ControlSnapshot m_Snapshot = new ControlSnapshot();
        readonly List<StateTransition> m_Log = new List<StateTransition>();

        Phase m_Phase = Phase.Kitting;
        float m_Elapsed;
        float m_Time;
        int m_CardIndex;
        int m_Cycles;
        string m_LimoCause = "BOOT";
        string m_CellCause = "BOOT";
        bool m_BoxInKitZone;
        bool m_BoxOnLimo;
        int m_Skewered;
        VoiceCode m_Voice = VoiceCode.None;
        float m_VoiceAt = -99f;
        KitEventCode m_KitEvent = KitEventCode.None;
        KitCancelReason m_CancelReason = KitCancelReason.None;
        float m_KitEventAt;

        // 버튼으로 들어온 가짜 입력
        bool m_Stopped;
        OperatorAction m_LastOperator = OperatorAction.None;
        float m_OperatorAt = -99f;
        /// <summary>-1 단계 흐름대로, 0 사람 없음, 1 사람 세움</summary>
        int m_PersonOverride = -1;

        public ControlSnapshot Snapshot { get { return m_Snapshot; } }

        public DemoControlSource()
        {
            m_Phases = new Dictionary<Phase, PhaseSpec>
            {
                { Phase.Kitting, Spec(LimoState.Idle, CellState.Kitting, 7f, 0f, 0f, 0, -1, 0) },
                { Phase.Packing, Spec(LimoState.Idle, CellState.Packing, 4f, 0f, 0f, 0, -1, 1) },
                { Phase.KitReady, Spec(LimoState.Idle, CellState.KitReady, 3f, 0f, 0f, 0, -1, 2) },
                { Phase.Handover, Spec(LimoState.Idle, CellState.KitReady, 3f, 0f, 0f, 0, -1, 2) },
                { Phase.HandoverCancel, Spec(LimoState.Idle, CellState.KitReady, 2.5f, 0f, 0f, 0, -1, 2) },
                { Phase.DepartWait, Spec(LimoState.DepartWait, CellState.WaitDelivery, 2f, 0f, 0f, 2, 3, -1) },
                { Phase.GoDown1, Spec(LimoState.Following, CellState.WaitDelivery, 4f, 0f, 0.42f, 2, 3, -1, SuctionProgram.None, true) },
                { Phase.PersonStop, Spec(LimoState.StoppedByPerson, CellState.WaitDelivery, 3f, 0.42f, 0.42f, 2, 3, -1, SuctionProgram.None, true) },
                { Phase.GoDown2, Spec(LimoState.Following, CellState.WaitDelivery, 4.5f, 0.42f, 1f, 2, 3, -1) },
                { Phase.UnloadFail, Spec(LimoState.Unloading, CellState.WaitDelivery, 6f, 1f, 1f, 2, 4, -1, SuctionProgram.Fail) },
                { Phase.Unload, Spec(LimoState.Unloading, CellState.WaitDelivery, 12f, 1f, 1f, 2, 4, -1, SuctionProgram.Unload) },
                { Phase.ReturnWait, Spec(LimoState.Unloading, CellState.CardReading, 2f, 1f, 1f, 2, 5, 6) },
                { Phase.GoBack1, Spec(LimoState.Following, CellState.CardReading, 2.5f, 1f, 0.6f, 1, 5, 6) },
                { Phase.GoBack2, Spec(LimoState.Following, CellState.ItemDetecting, 3f, 0.6f, 0.25f, 1, 5, 6) },
                { Phase.GoBack3, Spec(LimoState.Following, CellState.Skewering, 2.5f, 0.25f, 0f, 1, 5, 7) },
                { Phase.Skewer, Spec(LimoState.Idle, CellState.Skewering, 7f, 0f, 0f, 0, -1, 7) },
                { Phase.CellDone, Spec(LimoState.Idle, CellState.Done, 2.5f, 0f, 0f, 0, -1, 7) },
            };
        }

        static PhaseSpec Spec(LimoState limo, CellState cell, float duration, float from, float to,
            int destination, int limoStep, int cellStep,
            SuctionProgram suction = SuctionProgram.None, bool person = false)
        {
            return new PhaseSpec
            {
                Limo = limo, Cell = cell, Duration = duration, From = from, To = to,
                Destination = destination, LimoStep = limoStep, CellStep = cellStep,
                Suction = suction, Person = person
            };
        }

        PhaseSpec Current { get { return m_Phases[m_Phase]; } }

        float Progress { get { return Mathf.Clamp01(m_Elapsed / Current.Duration); } }

        public void Tick(float deltaTime)
        {
            m_Time += deltaTime;

            // 비상정지 중에는 단계가 더 가지 않는다 (계획안 5장: 재개 버튼을 눌러야 이어서 간다).
            if (!m_Stopped)
            {
                m_Elapsed += deltaTime;
                AdvanceCell();
                AdvanceHandover();
                if (m_Elapsed >= Current.Duration) LeavePhase();
            }

            ExpireVoice();
            Publish();
        }

        // ───── 버튼으로 들어오는 가짜 입력 (IControlCommands) ─────

        public void SendOperator(OperatorAction action)
        {
            m_LastOperator = action;
            m_OperatorAt = m_Time;

            if (action == OperatorAction.Stop && !m_Stopped)
            {
                m_Stopped = true;
                Log("LIMO", ControlVocabulary.Info(Current.Limo).Code, "STOPPED", "ESTOP", VoiceCode.None, "비상정지 버튼");
                Log("CELL", ControlVocabulary.Info(Current.Cell).Code, "PAUSED", "ESTOP", VoiceCode.None, null);
            }
            else if (action == OperatorAction.Resume && m_Stopped)
            {
                m_Stopped = false;
                Log("LIMO", "STOPPED", ControlVocabulary.Info(Current.Limo).Code, "RESUME", VoiceCode.Resume, "재개 버튼");
                Log("CELL", "PAUSED", ControlVocabulary.Info(Current.Cell).Code, "RESUME", VoiceCode.None, null);
            }
        }

        public void SendKitEvent(KitEventCode code, KitCancelReason reason)
        {
            if (code == KitEventCode.HandedOver)
            {
                // 키트가 준비되기 전에 올리면 계획안대로 NOT_READY 로 거른다.
                if (Current.Cell != CellState.KitReady)
                {
                    RecordKitEvent(KitEventCode.Cancelled, KitCancelReason.NotReady);
                    return;
                }
                RecordKitEvent(KitEventCode.HandedOver, KitCancelReason.None);
                m_BoxInKitZone = false;
                m_BoxOnLimo = true;
                GoTo(Phase.DepartWait, "HANDED_OVER", "HANDED_OVER", VoiceCode.None, "버튼으로 보낸 가짜 /kit_event");
                return;
            }
            RecordKitEvent(KitEventCode.Cancelled, reason);
        }

        public void ResetCell()
        {
            m_Stopped = false;
            m_Skewered = 0;
            m_BoxOnLimo = false;
            m_BoxInKitZone = false;
            m_KitEvent = KitEventCode.None;
            m_CancelReason = KitCancelReason.None;
            m_PersonOverride = -1;
            m_Snapshot.Kitted.Clear();
            GoTo(Phase.Kitting, "SIM_RESET", "SIM_RESET", VoiceCode.None, "/sim/reset_pose");
        }

        public void SetPerson(bool visible)
        {
            m_PersonOverride = visible ? 1 : 0;
        }

        /// <summary>단계를 건너뛴다. 상태가 바뀌면 전이 기록도 남긴다.</summary>
        void GoTo(Phase next, string limoCause, string cellCause, VoiceCode voice, string note)
        {
            PhaseSpec from = Current;
            PhaseSpec to = m_Phases[next];
            if (from.Limo != to.Limo)
            {
                m_LimoCause = limoCause;
                Log("LIMO", ControlVocabulary.Info(from.Limo).Code, ControlVocabulary.Info(to.Limo).Code,
                    limoCause, voice, note);
            }
            if (from.Cell != to.Cell)
            {
                m_CellCause = cellCause;
                Log("CELL", ControlVocabulary.Info(from.Cell).Code, ControlVocabulary.Info(to.Cell).Code,
                    cellCause, VoiceCode.None, null);
            }
            m_Phase = next;
            m_Elapsed = 0f;
        }

        void AdvanceCell()
        {
            float f = Progress;
            string[] card = s_Cards[m_CardIndex];

            if (m_Phase == Phase.Kitting)
            {
                int want = Mathf.Min(card.Length, Mathf.FloorToInt(f * (card.Length + 0.4f)));
                m_Snapshot.Kitted.Clear();
                for (int i = 0; i < want; i++) m_Snapshot.Kitted.Add(card[i]);
                m_BoxInKitZone = f > 0.2f;
            }

            if (m_Phase == Phase.Skewer || m_Phase == Phase.GoBack3)
            {
                float span = m_Phase == Phase.GoBack3 ? f * 0.3f : 0.3f + f * 0.7f;
                m_Skewered = Mathf.Min(card.Length, Mathf.FloorToInt(span * (card.Length + 0.4f)));
            }
        }

        void AdvanceHandover()
        {
            if (m_Phase != Phase.Handover) return;
            float f = Progress;
            if (f >= PickupAt) m_BoxInKitZone = false;
            if (f >= ReleaseAt) m_BoxOnLimo = true;
        }

        void LeavePhase()
        {
            PhaseSpec from = Current;
            Phase next;
            string limoCause = null;
            string cellCause = null;
            VoiceCode voice = VoiceCode.None;
            string note = null;

            switch (m_Phase)
            {
                case Phase.Kitting:
                    next = Phase.Packing; cellCause = "KITTING_DONE"; break;
                case Phase.Packing:
                    next = Phase.KitReady; cellCause = "PACK_CHECK_OK"; voice = VoiceCode.KitReady; break;
                case Phase.KitReady:
                    next = m_Cycles % 2 == 1 ? Phase.HandoverCancel : Phase.Handover;
                    note = m_Cycles % 2 == 1 ? "전달 오인식 거르기 (S5)" : "사람이 키트박스를 LIMO 에 올림";
                    break;
                case Phase.Handover:
                    RecordKitEvent(KitEventCode.HandedOver, KitCancelReason.None);
                    next = Phase.DepartWait; limoCause = "HANDED_OVER"; cellCause = "HANDED_OVER"; break;
                case Phase.HandoverCancel:
                    RecordKitEvent(KitEventCode.Cancelled, KitCancelReason.NoObject);
                    next = Phase.KitReady; note = "CANCELLED(NO_OBJECT) · 출발하지 않음"; break;
                case Phase.DepartWait:
                    next = Phase.GoDown1; limoCause = "DEPART_TIMER"; break;
                case Phase.GoDown1:
                    next = Phase.PersonStop; limoCause = "PERSON"; voice = VoiceCode.PersonStop; break;
                case Phase.PersonStop:
                    next = Phase.GoDown2; limoCause = "PERSON_CLEARED"; voice = VoiceCode.Resume; break;
                case Phase.GoDown2:
                    next = m_Cycles % 3 == 2 ? Phase.UnloadFail : Phase.Unload;
                    limoCause = "ARRIVED_DELIVERY"; break;
                case Phase.UnloadFail:
                    next = Phase.Unload; voice = VoiceCode.SuctionFailed; note = "SUCTION_LOST · 재시도 (S7)"; break;
                case Phase.Unload:
                    m_BoxOnLimo = true;
                    next = Phase.ReturnWait; cellCause = "UNLOAD_DONE"; break;
                case Phase.ReturnWait:
                    next = Phase.GoBack1; limoCause = "RETURN_TIMER"; break;
                case Phase.GoBack1:
                    next = Phase.GoBack2; cellCause = "CARD_READ_OK"; break;
                case Phase.GoBack2:
                    next = Phase.GoBack3; cellCause = "ITEMS_FOUND"; break;
                case Phase.GoBack3:
                    next = Phase.Skewer; limoCause = "ARRIVED_KITTING"; break;
                case Phase.Skewer:
                    next = Phase.CellDone; cellCause = "SKEWER_DONE"; voice = VoiceCode.SkewerDone; break;
                default:
                    m_Cycles++;
                    m_CardIndex = (m_CardIndex + 1) % s_Cards.Length;
                    m_Skewered = 0;
                    m_BoxOnLimo = false;
                    m_Snapshot.Kitted.Clear();
                    next = Phase.Kitting; cellCause = "NEXT_KIT"; break;
            }

            PhaseSpec to = m_Phases[next];
            bool limoChanged = from.Limo != to.Limo;
            bool cellChanged = from.Cell != to.Cell;

            if (limoChanged)
            {
                if (limoCause != null) m_LimoCause = limoCause;
                Log("LIMO", ControlVocabulary.Info(from.Limo).Code, ControlVocabulary.Info(to.Limo).Code,
                    m_LimoCause, voice, note);
            }
            if (cellChanged)
            {
                if (cellCause != null) m_CellCause = cellCause;
                Log("CELL", ControlVocabulary.Info(from.Cell).Code, ControlVocabulary.Info(to.Cell).Code,
                    m_CellCause, limoChanged ? VoiceCode.None : voice, limoChanged ? null : note);
            }
            if (!limoChanged && !cellChanged && voice != VoiceCode.None)
            {
                SetVoice(voice);
            }

            m_Phase = next;
            m_Elapsed = 0f;
        }

        void Log(string track, string fromCode, string toCode, string cause, VoiceCode voice, string note)
        {
            m_Log.Insert(0, new StateTransition
            {
                Clock = ControlSnapshot.FormatClock(m_Time),
                Track = track, From = fromCode, To = toCode, Cause = cause, Voice = voice, Note = note
            });
            if (m_Log.Count > TransitionCapacity) m_Log.RemoveAt(m_Log.Count - 1);
            if (voice != VoiceCode.None) SetVoice(voice);
        }

        void SetVoice(VoiceCode voice)
        {
            m_Voice = voice;
            m_VoiceAt = m_Time;
        }

        void ExpireVoice()
        {
            bool sticky = m_Phase == Phase.PersonStop || m_Phase == Phase.UnloadFail;
            if (m_Voice != VoiceCode.None && !sticky && m_Time - m_VoiceAt > VoiceHoldSeconds)
            {
                m_Voice = VoiceCode.None;
            }
        }

        void RecordKitEvent(KitEventCode code, KitCancelReason reason)
        {
            m_KitEvent = code;
            m_CancelReason = reason;
            m_KitEventAt = m_Time;
        }

        // ───── 스냅샷 채우기 ─────

        void Publish()
        {
            PhaseSpec p = Current;
            float f = Progress;
            ControlSnapshot s = m_Snapshot;

            s.Clock = m_Time;
            s.Limo = p.Limo;
            s.LimoCause = m_LimoCause;
            s.Destination = p.Destination;
            s.RoutePosition = p.From + (p.To - p.From) * f;

            // 비상정지 중이면 LIMO 는 STOPPED 로 덮어쓴다 (우선순위 3).
            if (m_Stopped)
            {
                s.Limo = LimoState.Stopped;
                s.LimoCause = "ESTOP";
            }

            bool moving = !m_Stopped && p.Limo == LimoState.Following;
            s.LinearMps = moving ? 0.3f + Mathf.Sin(m_Time * 2.3f) * 0.012f : 0f;
            s.AngularRadps = moving ? Mathf.Sin(m_Time * 3.1f) * 0.02f : 0f;
            s.LineError = moving ? Mathf.Sin(m_Time * 1.7f) * 0.08f : 0f;
            s.LineFailRatio = moving ? Mathf.Max(0f, 2f + Mathf.Sin(m_Time * 0.9f) * 2f) : 0f;

            s.Cell = m_Stopped ? CellState.Paused : p.Cell;
            s.CellCause = m_Stopped ? "ESTOP" : m_CellCause;
            s.CardId = s_CardIds[m_CardIndex];
            s.Sequence.Clear();
            s.Sequence.AddRange(s_Cards[m_CardIndex]);
            s.Skewered = m_Skewered;
            s.Cycles = m_Cycles;

            PublishHandover(f);
            PublishSuction(f);

            s.Voice = m_Voice;
            s.VoiceAt = m_VoiceAt;
            // OperatorCommand 는 버튼을 누르지 않아도 최신 값을 5 Hz 로 보낸다.
            // 누른 뒤 2초가 지나면 NONE 으로 돌아간다.
            s.Operator = m_Time - m_OperatorAt < 2f ? m_LastOperator : OperatorAction.None;
            s.EstopLatched = m_Stopped;

            bool personByPhase = p.Person && (m_Phase == Phase.PersonStop || s.RoutePosition >= 0.2f);
            s.PersonVisible = m_PersonOverride == 1 || (m_PersonOverride != 0 && personByPhase);
            s.PersonDistance = s.PersonVisible ? Mathf.Max(0.55f, 1.6f - Mathf.Abs(s.RoutePosition - 0.42f) * 4f) : 0f;
            s.WebcamFps = 28.6f + Mathf.Sin(m_Time) * 0.8f;

            PublishFlow(f);
            PublishTopics();
            PublishGauges();

            s.Transitions.Clear();
            s.Transitions.AddRange(m_Log);
        }

        void PublishHandover(float f)
        {
            ControlSnapshot s = m_Snapshot;
            s.HandoverEnabled = s.Cell == CellState.KitReady;
            s.BoxInKitZone = m_BoxInKitZone;
            s.BoxOnLimo = m_BoxOnLimo;
            s.Carried = 0f;

            if (m_Phase == Phase.Handover)
            {
                if (f < PickupAt) { s.HandoverPhase = "REACHING"; s.HandoverPhaseText = "키트박스 구역에 손 머묾"; }
                else if (f < ReleaseAt)
                {
                    s.HandoverPhase = "CARRYING";
                    s.HandoverPhaseText = "박스 없어짐 · 적재 구역으로";
                    s.Carried = (f - PickupAt) * Current.Duration;
                }
                else { s.HandoverPhase = "RELEASED"; s.HandoverPhaseText = "적재 구역에서 손 뗌"; }
            }
            else if (m_Phase == Phase.HandoverCancel)
            {
                bool cancelled = f >= ReleaseAt;
                s.HandoverPhase = cancelled ? "CANCELLED" : "REACHING";
                s.HandoverPhaseText = cancelled ? "취소" : "키트박스 구역에 손 머묾";
            }
            else if (s.HandoverEnabled) { s.HandoverPhase = "WAIT"; s.HandoverPhaseText = "키트박스 구역의 손 대기"; }
            else { s.HandoverPhase = "OFF"; s.HandoverPhaseText = "KIT_READY 전 · 감지 꺼짐"; }

            s.LastKitEvent = m_KitEvent;
            s.LastCancelReason = m_CancelReason;
            s.LastKitEventAt = m_KitEventAt;
        }

        void PublishSuction(float f)
        {
            ControlSnapshot s = m_Snapshot;
            SuctionProgram program = Current.Suction;

            if (m_Phase == Phase.ReturnWait)
            {
                s.Suction = SuctionStatusCode.Done;
                s.SuctionStep = SuctionStep.Home;
                s.SuctionLabel = "하역 완료";
                s.VacuumKpa = 0f;
                s.SuctionFailReason = null;
            }
            else if (program == SuctionProgram.Fail)
            {
                bool failed = f >= SuctionFailAt;
                s.Suction = failed ? SuctionStatusCode.Failed : SuctionStatusCode.Busy;
                s.SuctionStep = failed ? SuctionStep.Home : SuctionStep.LidOff;
                s.SuctionLabel = failed ? "흡착 놓침 · 정지 후 재시도 대기" : "뚜껑 흡착";
                s.VacuumKpa = failed ? 0f : 58f;
                s.SuctionFailReason = failed ? "SUCTION_LOST" : null;
            }
            else if (program == SuctionProgram.Unload)
            {
                s.Suction = SuctionStatusCode.Busy;
                s.SuctionFailReason = null;
                if (f < 0.33f) { s.SuctionStep = SuctionStep.LidOff; s.SuctionLabel = "뚜껑 열어 내려두기"; }
                else if (f < 0.54f) { s.SuctionStep = SuctionStep.PickBox; s.SuctionLabel = "박스 흡착"; }
                else if (f < 0.78f) { s.SuctionStep = SuctionStep.Pour; s.SuctionLabel = "재료 배치 구역에 쏟기"; }
                else if (f < 0.9f) { s.SuctionStep = SuctionStep.PlaceBox; s.SuctionLabel = "박스 되돌려 놓기"; }
                else if (f < 0.98f) { s.SuctionStep = SuctionStep.LidOn; s.SuctionLabel = "뚜껑 덮기"; }
                else { s.SuctionStep = SuctionStep.Home; s.SuctionLabel = "대기 자세 복귀"; }
                bool holding = s.SuctionStep != SuctionStep.Home;
                s.VacuumKpa = holding ? 62f + Mathf.Sin(m_Time * 8f) * 1.5f : 0f;
            }
            else
            {
                s.Suction = SuctionStatusCode.Idle;
                s.SuctionStep = SuctionStep.Home;
                s.SuctionLabel = "대기 자세";
                s.VacuumKpa = 0f;
                s.SuctionFailReason = null;
            }

            s.SuctionRequestId = string.Format("UNLOAD-{0:000}", m_Cycles + 1);
        }

        void PublishFlow(float f)
        {
            ControlSnapshot s = m_Snapshot;
            PhaseSpec p = Current;
            int furthest = Mathf.Max(p.LimoStep, p.CellStep);

            s.Flow.Clear();
            for (int i = 0; i < s_FlowTitles.Length; i++)
            {
                bool active = i == p.LimoStep || i == p.CellStep;
                s.Flow.Add(new FlowStepState
                {
                    Title = s_FlowTitles[i],
                    Subtitle = s_FlowSubtitles[i],
                    ByHuman = i == 2,
                    Active = active,
                    Done = !active && i < furthest,
                    Progress = active ? f : 0f
                });
            }
        }

        void PublishTopics()
        {
            ControlSnapshot s = m_Snapshot;
            s.Topics.Clear();
            for (int i = 0; i < s_Topics.Length; i++)
            {
                var spec = s_Topics[i];
                float age = spec.BaseAge + Mathf.Abs(Mathf.Sin(m_Time * (1.3f + i))) * spec.Limit * 0.12f;
                s.Topics.Add(new TopicHealth
                {
                    Name = spec.Name, Description = spec.Description, Age = age, Limit = spec.Limit
                });
            }
        }

        void PublishGauges()
        {
            ControlSnapshot s = m_Snapshot;
            s.Gauges.Clear();
            s.Gauges.Add(new Gauge { Label = "선속도", Unit = "m/s", Criterion = "기본 0.30 · 하역 중 0", Value = s.LinearMps });
            s.Gauges.Add(new Gauge { Label = "각속도", Unit = "rad/s", Criterion = "곡선 구간에서 오름", Value = s.AngularRadps });
            s.Gauges.Add(new Gauge { Label = "라인 오차", Unit = "", Criterion = "-1 왼쪽 … +1 오른쪽", Value = s.LineError });
            s.Gauges.Add(new Gauge { Label = "라인 실패율", Unit = "%", Criterion = "3초 미검출이면 LINE_LOST", Value = s.LineFailRatio });
            s.Gauges.Add(new Gauge { Label = "진공 압력", Unit = "kPa", Criterion = "흡착 중 50 kPa 아래면 놓침", Value = s.VacuumKpa });
            s.Gauges.Add(new Gauge
            {
                Label = "웹캠", Unit = "fps", Criterion = "15 fps 미만이면 경고",
                Value = s.WebcamFps, Warn = s.WebcamFps < 15f
            });
        }
    }
}
