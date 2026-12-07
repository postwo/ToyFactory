// 관제 화면이 한 번에 받아 그리는 값 묶음.
// 계획안 7장 '중앙 관제 화면' 표의 구획별 값을 그대로 담는다.
// 지금은 DemoControlSource 가 채우고, limo_msgs·cell_msgs 가 생기면 ROS 소스가 채운다.
using System.Collections.Generic;

namespace ToyFactory.Control
{
    /// <summary>작업 흐름 한 칸 (계획안 1장)</summary>
    public struct FlowStepState
    {
        public string Title;
        public string Subtitle;
        /// <summary>사람이 하는 단계</summary>
        public bool ByHuman;
        public bool Active;
        public bool Done;
        /// <summary>지금 단계의 진행률 0~1</summary>
        public float Progress;
    }

    /// <summary>상태 전이 한 줄. LIMO 는 /state_event, 셀은 /cell_status 에서 온다.</summary>
    public struct StateTransition
    {
        public string Clock;
        /// <summary>"LIMO" 또는 "CELL"</summary>
        public string Track;
        public string From;
        public string To;
        public string Cause;
        public VoiceCode Voice;
        public string Note;
    }

    /// <summary>입력 토픽 하나의 수신 상태</summary>
    public struct TopicHealth
    {
        public string Name;
        public string Description;
        /// <summary>마지막 수신 후 지난 시간(초)</summary>
        public float Age;
        /// <summary>이 시간을 넘기면 끊김 (계획안 9장)</summary>
        public float Limit;

        public float Ratio
        {
            get { return Limit <= 0f ? 0f : Age / Limit; }
        }

        public Tone Tone
        {
            get { return Ratio >= 1f ? Control.Tone.Fault : Ratio >= 0.5f ? Control.Tone.Wait : Control.Tone.Go; }
        }

        public string Label
        {
            get { return Ratio >= 1f ? "끊김" : Ratio >= 0.5f ? "지연" : "정상"; }
        }
    }

    /// <summary>계기 띠 한 칸</summary>
    public struct Gauge
    {
        public string Label;
        public string Unit;
        public string Criterion;
        public float Value;
        public bool Warn;
    }

    public class ControlSnapshot
    {
        /// <summary>셀을 켠 뒤 지난 시간(초)</summary>
        public float Clock;

        // ── LIMO 상태 머신 (/state_event, /robot_status) ──
        public LimoState Limo = LimoState.Idle;
        public string LimoCause = "BOOT";
        /// <summary>0 없음, 1 키팅 구역, 2 재료 배송지</summary>
        public int Destination;
        /// <summary>바닥 라인 위치 0~1 (0 = 키팅 구역, 1 = 재료 배송지)</summary>
        public float RoutePosition;
        public float LinearMps;
        public float AngularRadps;
        public float LineError;
        public float LineFailRatio;

        // ── 셀 작업 관리 (/cell_status) ──
        public CellState Cell = CellState.CellIdle;
        public string CellCause = "BOOT";
        public string CardId = "—";
        public readonly List<string> Sequence = new List<string>();
        public readonly List<string> Kitted = new List<string>();
        public int Skewered;
        public int Cycles;

        // ── 전달 감지 (/kit_event) ──
        public bool HandoverEnabled;
        public string HandoverPhase = "OFF";
        public string HandoverPhaseText = "KIT_READY 전 · 감지 꺼짐";
        public bool BoxInKitZone;
        public bool BoxOnLimo;
        /// <summary>박스를 쥔 뒤 지난 시간과 제한 시간(초)</summary>
        public float Carried;
        public float CarryLimit = 5f;
        public KitEventCode LastKitEvent = KitEventCode.None;
        public KitCancelReason LastCancelReason = KitCancelReason.None;
        public float LastKitEventAt;

        // ── 흡착 하역 (/suction_status) ──
        public SuctionStatusCode Suction = SuctionStatusCode.Idle;
        public SuctionStep SuctionStep = SuctionStep.Home;
        public string SuctionLabel = "대기 자세";
        public float VacuumKpa;
        public string SuctionRequestId = "—";
        public string SuctionFailReason;

        // ── 음성 안내 (/voice_event) ──
        public VoiceCode Voice = VoiceCode.None;
        public float VoiceAt;

        // ── 운영자 입력 (/operator_command) ──
        public OperatorAction Operator = OperatorAction.None;
        public bool EstopLatched;

        // ── 경로 위 감지 (/detections) · 인식 (/perception_stats) ──
        public bool PersonVisible;
        public float PersonDistance;
        public float WebcamFps = 30f;

        public readonly List<FlowStepState> Flow = new List<FlowStepState>();
        public readonly List<StateTransition> Transitions = new List<StateTransition>();
        public readonly List<TopicHealth> Topics = new List<TopicHealth>();
        public readonly List<Gauge> Gauges = new List<Gauge>();

        public PriorityKey Priority
        {
            get { return ControlVocabulary.PriorityOf(Limo); }
        }

        public string DestinationText
        {
            get { return Destination == 1 ? "1 키팅 구역" : Destination == 2 ? "2 재료 배송지" : "—"; }
        }

        /// <summary>mm:ss.s</summary>
        public static string FormatClock(float seconds)
        {
            int m = (int)(seconds / 60f);
            float s = seconds - m * 60f;
            return string.Format("{0:00}:{1:00.0}", m, s);
        }
    }

    /// <summary>관제 화면에 값을 대 주는 곳. 지금은 시연용, 나중에 ROS 구독 노드.</summary>
    public interface IControlSource
    {
        ControlSnapshot Snapshot { get; }
        void Tick(float deltaTime);
    }

    /// <summary>
    /// 시뮬레이션 제어와 가짜 입력 (계획안 7장).
    /// 버튼 입력과 전달 동작은 시뮬레이션 안에서 받을 수 없으므로, 자동 테스트에서는
    /// 정해진 시각에 /operator_command 와 /kit_event 를 발행하는 가짜 퍼블리셔를 쓴다.
    /// 화면의 버튼은 그 가짜 퍼블리셔를 사람이 손으로 누르는 것에 해당한다.
    /// 관제 화면 자체는 보기 전용이고, 이 길은 시뮬레이션 쪽에만 닿는다.
    /// </summary>
    public interface IControlCommands
    {
        /// <summary>/operator_command — 비상정지·재개 버튼</summary>
        void SendOperator(OperatorAction action);

        /// <summary>/kit_event — 전달 완료·취소</summary>
        void SendKitEvent(KitEventCode code, KitCancelReason reason);

        /// <summary>/sim/reset_pose — 셀을 처음으로</summary>
        void ResetCell();

        /// <summary>/sim/spawn_person — 경로 위 사람 세우기·치우기</summary>
        void SetPerson(bool visible);
    }
}
