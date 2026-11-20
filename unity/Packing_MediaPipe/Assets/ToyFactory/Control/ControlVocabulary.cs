// 계획안 5장(상태 머신)과 부록 A(메시지)의 상태·이벤트·음성·우선순위 용어.
// 화면에 쓰는 코드는 여기서만 정의하고, 계획안이 바뀌면 이 파일을 먼저 고친다.
// 상태명은 한글로 번역하지 않는다 (CONVENTIONS 6.5). label 은 옆에 붙이는 설명이다.
using System.Collections.Generic;
using UnityEngine;

namespace ToyFactory.Control
{
    /// <summary>화면에서 쓰는 상태 색. CSS 쪽 tone 과 같은 이름을 쓴다.</summary>
    public enum Tone
    {
        Go,
        Wait,
        Alert,
        Fault,
        Hold
    }

    /// <summary>LIMO 상태 머신 (계획안 5장)</summary>
    public enum LimoState
    {
        Idle,
        DepartWait,
        Following,
        Unloading,
        Stopped,
        StoppedByPerson,
        StoppedByObstacle,
        LineLost,
        SafeStop
    }

    /// <summary>셀 작업 상태 (계획안 5장)</summary>
    public enum CellState
    {
        CellIdle,
        Kitting,
        Packing,
        KitReady,
        WaitDelivery,
        CardReading,
        ItemDetecting,
        Skewering,
        Done,
        Paused,
        Failed
    }

    /// <summary>LIMO 상태 머신 우선순위 (높은 순)</summary>
    public enum PriorityKey
    {
        Safe,
        Detect,
        Estop,
        UnloadHold,
        Arrive,
        Pid
    }

    /// <summary>음성 안내 (VoiceEvent.msg)</summary>
    public enum VoiceCode
    {
        None,
        PersonStop,
        ObstacleStop,
        Resume,
        SafeStop,
        KitReady,
        PackFailed,
        SuctionFailed,
        ItemMissing,
        CardUnclear,
        SkewerDone,
        CameraTimeout
    }

    /// <summary>전달 감지 결과 (KitEvent.msg)</summary>
    public enum KitEventCode
    {
        None,
        HandedOver,
        Cancelled
    }

    /// <summary>전달 취소 사유 (KitEvent.cancel_reason)</summary>
    public enum KitCancelReason
    {
        None,
        NoObject,
        OutOfZone,
        Timeout,
        NotReady
    }

    /// <summary>운영자 입력 (OperatorCommand.msg)</summary>
    public enum OperatorAction
    {
        None,
        Resume,
        Stop
    }

    /// <summary>흡착 하역 상태 (SuctionStatus.msg)</summary>
    public enum SuctionStatusCode
    {
        Idle,
        Busy,
        Done,
        Failed
    }

    /// <summary>흡착 하역 단계 (SuctionStatus.step)</summary>
    public enum SuctionStep
    {
        LidOff,
        PickBox,
        Pour,
        PlaceBox,
        LidOn,
        Home
    }

    /// <summary>상태 하나의 표시용 정보</summary>
    public struct StateInfo
    {
        public string Code;
        /// <summary>무슨 상태인지 한 줄 설명</summary>
        public string Label;
        /// <summary>계획안 5장 표의 "빠져나가는 조건"</summary>
        public string Exit;
        public Tone Tone;

        public StateInfo(string code, string label, string exit, Tone tone)
        {
            Code = code;
            Label = label;
            Exit = exit;
            Tone = tone;
        }
    }

    public static class ControlVocabulary
    {
        public static readonly Dictionary<LimoState, StateInfo> Limo = new Dictionary<LimoState, StateInfo>
        {
            { LimoState.Idle, new StateInfo("IDLE", "키팅 구역 대기", "HANDED_OVER → DEPART_WAIT", Tone.Wait) },
            { LimoState.DepartWait, new StateInfo("DEPART_WAIT", "출발 전 2초 대기", "2초 경과 → FOLLOWING(목적지 2)", Tone.Go) },
            { LimoState.Following, new StateInfo("FOLLOWING", "라인 주행", "2번 마커 → UNLOADING, 1번 마커 → IDLE", Tone.Go) },
            { LimoState.Unloading, new StateInfo("UNLOADING", "흡착 하역 중 정지 고정", "DONE → 2초 뒤 FOLLOWING(목적지 1)", Tone.Hold) },
            { LimoState.Stopped, new StateInfo("STOPPED", "비상정지", "재개 버튼 → 이전 상태", Tone.Hold) },
            { LimoState.StoppedByPerson, new StateInfo("STOPPED_BY_PERSON", "사람 감지 정지", "1초 연속 미감지 → 이전 상태", Tone.Alert) },
            { LimoState.StoppedByObstacle, new StateInfo("STOPPED_BY_OBSTACLE", "물건 감지 정지", "1초 연속 미감지 → 이전 상태", Tone.Alert) },
            { LimoState.LineLost, new StateInfo("LINE_LOST", "라인 분실", "라인 위에 놓고 재개 버튼 → FOLLOWING", Tone.Fault) },
            { LimoState.SafeStop, new StateInfo("SAFE_STOP", "안전 정지", "토픽 복구 후 재개 버튼 → 이전 상태", Tone.Fault) },
        };

        public static readonly Dictionary<CellState, StateInfo> Cell = new Dictionary<CellState, StateInfo>
        {
            { CellState.CellIdle, new StateInfo("CELL_IDLE", "FR5 대기", "키팅 요청 → KITTING", Tone.Wait) },
            { CellState.Kitting, new StateInfo("KITTING", "재료 담는 중", "완료 → PACKING, 재료 없음 → FAILED", Tone.Go) },
            { CellState.Packing, new StateInfo("PACKING", "뚜껑 덮기와 확인", "확인 통과 → KIT_READY", Tone.Go) },
            { CellState.KitReady, new StateInfo("KIT_READY", "전달 대기 (감지 켜짐)", "HANDED_OVER → WAIT_DELIVERY", Tone.Wait) },
            { CellState.WaitDelivery, new StateInfo("WAIT_DELIVERY", "운반·하역 대기", "하역 DONE → CARD_READING", Tone.Wait) },
            { CellState.CardReading, new StateInfo("CARD_READING", "카드 순서 읽기", "성공 → ITEM_DETECTING", Tone.Go) },
            { CellState.ItemDetecting, new StateInfo("ITEM_DETECTING", "재료 인식·누락 확인", "모두 있음 → SKEWERING", Tone.Go) },
            { CellState.Skewering, new StateInfo("SKEWERING", "꼬챙이 꽂기", "모두 꽂음 → DONE", Tone.Go) },
            { CellState.Done, new StateInfo("DONE", "완성", "다음 키팅 요청 → KITTING", Tone.Go) },
            { CellState.Paused, new StateInfo("PAUSED", "비상정지로 정지", "재개 버튼 → 이전 상태 (단계 처음부터)", Tone.Hold) },
            { CellState.Failed, new StateInfo("FAILED", "실패 (음성 안내)", "원인 해결 후 재개 버튼 → 실패한 단계부터", Tone.Fault) },
        };

        static readonly Dictionary<VoiceCode, string> s_Voice = new Dictionary<VoiceCode, string>
        {
            { VoiceCode.None, "" },
            { VoiceCode.PersonStop, "사람이 감지되어 정지합니다" },
            { VoiceCode.ObstacleStop, "앞에 물건이 있어 정지합니다" },
            { VoiceCode.Resume, "다시 출발합니다" },
            { VoiceCode.SafeStop, "센서 연결이 끊겨 정지합니다" },
            { VoiceCode.KitReady, "키트가 준비되었습니다" },
            { VoiceCode.PackFailed, "뚜껑이 덮이지 않았습니다" },
            { VoiceCode.SuctionFailed, "하역에 실패했습니다" },
            { VoiceCode.ItemMissing, "재료가 부족합니다" },
            { VoiceCode.CardUnclear, "카드를 읽을 수 없습니다" },
            { VoiceCode.SkewerDone, "꼬챙이 작업을 마쳤습니다" },
            { VoiceCode.CameraTimeout, "카메라 연결이 끊겼습니다" },
        };

        static readonly Dictionary<KitCancelReason, string> s_CancelReason = new Dictionary<KitCancelReason, string>
        {
            { KitCancelReason.None, "" },
            { KitCancelReason.NoObject, "빈손으로 손을 뗐습니다" },
            { KitCancelReason.OutOfZone, "적재 구역 밖에서 손을 뗐습니다" },
            { KitCancelReason.Timeout, "쥐고 있는 동안 제한 시간을 넘겼습니다" },
            { KitCancelReason.NotReady, "키트 준비 전에 올렸습니다" },
        };

        /// <summary>우선순위 규칙: 코드, 설명, 적용 범위 (계획안 5장, 높은 순)</summary>
        public static readonly (PriorityKey Key, string Label, string Scope)[] Priorities =
        {
            (PriorityKey.Safe, "안전 정지", "필수 입력 끊김"),
            (PriorityKey.Detect, "사람·물건 감지 정지", "음성 안내"),
            (PriorityKey.Estop, "비상정지 버튼 정지", "버튼"),
            (PriorityKey.UnloadHold, "흡착 하역 중 정지 고정", "속도 0"),
            (PriorityKey.Arrive, "스테이션 도착 정지", "ArUco 마커"),
            (PriorityKey.Pid, "라인 주행 PID", "/line_error"),
        };

        static readonly Dictionary<LimoState, PriorityKey> s_PriorityByState = new Dictionary<LimoState, PriorityKey>
        {
            { LimoState.SafeStop, PriorityKey.Safe },
            { LimoState.LineLost, PriorityKey.Safe },
            { LimoState.StoppedByPerson, PriorityKey.Detect },
            { LimoState.StoppedByObstacle, PriorityKey.Detect },
            { LimoState.Stopped, PriorityKey.Estop },
            { LimoState.Unloading, PriorityKey.UnloadHold },
            { LimoState.Idle, PriorityKey.Arrive },
            { LimoState.DepartWait, PriorityKey.Arrive },
            { LimoState.Following, PriorityKey.Pid },
        };

        public static StateInfo Info(LimoState state)
        {
            return Limo[state];
        }

        public static StateInfo Info(CellState state)
        {
            return Cell[state];
        }

        public static PriorityKey PriorityOf(LimoState state)
        {
            return s_PriorityByState[state];
        }

        public static string VoiceText(VoiceCode code)
        {
            string text;
            return s_Voice.TryGetValue(code, out text) ? text : "";
        }

        public static Tone VoiceTone(VoiceCode code)
        {
            switch (code)
            {
                case VoiceCode.Resume:
                case VoiceCode.KitReady:
                case VoiceCode.SkewerDone:
                    return Tone.Go;
                case VoiceCode.SafeStop:
                case VoiceCode.SuctionFailed:
                case VoiceCode.PackFailed:
                case VoiceCode.CameraTimeout:
                    return Tone.Fault;
                default:
                    return Tone.Alert;
            }
        }

        public static string CancelReasonText(KitCancelReason reason)
        {
            string text;
            return s_CancelReason.TryGetValue(reason, out text) ? text : "";
        }

        /// <summary>UPPER_SNAKE_CASE 코드 문자열. 로그와 화면에 그대로 쓴다.</summary>
        public static string Code(SuctionStep step)
        {
            switch (step)
            {
                case SuctionStep.LidOff: return "LID_OFF";
                case SuctionStep.PickBox: return "PICK_BOX";
                case SuctionStep.Pour: return "POUR";
                case SuctionStep.PlaceBox: return "PLACE_BOX";
                case SuctionStep.LidOn: return "LID_ON";
                default: return "HOME";
            }
        }

        public static string Code(SuctionStatusCode status)
        {
            return status.ToString().ToUpperInvariant();
        }

        public static string Code(OperatorAction action)
        {
            return action.ToString().ToUpperInvariant();
        }

        public static string Code(KitEventCode code)
        {
            return code == KitEventCode.HandedOver ? "HANDED_OVER" : "CANCELLED";
        }

        public static string Code(KitCancelReason reason)
        {
            switch (reason)
            {
                case KitCancelReason.NoObject: return "NO_OBJECT";
                case KitCancelReason.OutOfZone: return "OUT_OF_ZONE";
                case KitCancelReason.Timeout: return "TIMEOUT";
                case KitCancelReason.NotReady: return "NOT_READY";
                default: return "NONE";
            }
        }

        public static string Code(VoiceCode code)
        {
            switch (code)
            {
                case VoiceCode.PersonStop: return "PERSON_STOP";
                case VoiceCode.ObstacleStop: return "OBSTACLE_STOP";
                case VoiceCode.Resume: return "RESUME";
                case VoiceCode.SafeStop: return "SAFE_STOP";
                case VoiceCode.KitReady: return "KIT_READY";
                case VoiceCode.PackFailed: return "PACK_FAILED";
                case VoiceCode.SuctionFailed: return "SUCTION_FAILED";
                case VoiceCode.ItemMissing: return "ITEM_MISSING";
                case VoiceCode.CardUnclear: return "CARD_UNCLEAR";
                case VoiceCode.SkewerDone: return "SKEWER_DONE";
                case VoiceCode.CameraTimeout: return "CAMERA_TIMEOUT";
                default: return "NONE";
            }
        }

        /// <summary>USS 클래스 이름. 색은 ControlPanel.uss 에서 정한다.</summary>
        public static string ToneClass(Tone tone)
        {
            return "t-" + tone.ToString().ToLowerInvariant();
        }

        /// <summary>USS 가 없을 때를 대비한 기본 색. 화면이 흑백이 되지 않게 한다.</summary>
        public static Color ToneColor(Tone tone)
        {
            switch (tone)
            {
                case Tone.Go: return new Color(0.24f, 0.81f, 0.57f);
                case Tone.Wait: return new Color(0.95f, 0.76f, 0.31f);
                case Tone.Alert: return new Color(1f, 0.54f, 0.24f);
                case Tone.Fault: return new Color(1f, 0.42f, 0.47f);
                default: return new Color(0.67f, 0.71f, 0.76f);
            }
        }
    }
}
