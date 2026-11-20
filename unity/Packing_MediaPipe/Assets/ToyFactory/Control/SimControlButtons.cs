// 시뮬레이션 제어와 가짜 입력 버튼 (계획안 7장 '자동 실행 구성').
//
// 버튼 입력과 전달 동작은 시뮬레이션 안에서 받을 수 없어서, 자동 테스트는 정해진 시각에
// /operator_command 와 /kit_event 를 발행하는 가짜 퍼블리셔를 씁니다. 이 버튼들은 그걸
// 사람이 손으로 누르는 것에 해당합니다. 관제 화면 자체는 보기 전용이고, 여기만 시뮬레이션
// 쪽으로 명령이 나갑니다.
//
// 각 메서드는 Button 의 On Click () 에 그대로 연결됩니다. 에디터에서 연결을 바꿔도 됩니다.
using UnityEngine;
using UnityEngine.UI;

namespace ToyFactory.Control
{
    [AddComponentMenu("ToyFactory/Sim Control Buttons")]
    public class SimControlButtons : MonoBehaviour
    {
        [Tooltip("비워 두면 씬에서 찾습니다")]
        [SerializeField] ControlPanelUgui m_Panel;

        [Tooltip("마지막으로 누른 것을 적을 곳 (없어도 됩니다)")]
        [SerializeField] Text m_Status;

        bool m_PersonOn;

        void Awake()
        {
            if (m_Panel == null) m_Panel = GetComponentInParent<ControlPanelUgui>();
            if (m_Panel == null) m_Panel = Object.FindAnyObjectByType<ControlPanelUgui>();
        }

        IControlCommands Commands
        {
            get { return m_Panel == null ? null : m_Panel.Commands; }
        }

        /// <summary>비상정지 버튼 → /operator_command STOP</summary>
        public void OnEmergencyStop()
        {
            IControlCommands c = Commands;
            if (c == null) { Warn(); return; }
            c.SendOperator(OperatorAction.Stop);
            Report("/operator_command  STOP");
        }

        /// <summary>재개 버튼 → /operator_command RESUME</summary>
        public void OnResume()
        {
            IControlCommands c = Commands;
            if (c == null) { Warn(); return; }
            c.SendOperator(OperatorAction.Resume);
            Report("/operator_command  RESUME");
        }

        /// <summary>전달 완료 → /kit_event HANDED_OVER</summary>
        public void OnHandedOver()
        {
            IControlCommands c = Commands;
            if (c == null) { Warn(); return; }
            c.SendKitEvent(KitEventCode.HandedOver, KitCancelReason.None);
            Report("/kit_event  HANDED_OVER");
        }

        /// <summary>전달 취소(빈손) → /kit_event CANCELLED(NO_OBJECT)</summary>
        public void OnCancelNoObject()
        {
            IControlCommands c = Commands;
            if (c == null) { Warn(); return; }
            c.SendKitEvent(KitEventCode.Cancelled, KitCancelReason.NoObject);
            Report("/kit_event  CANCELLED(NO_OBJECT)");
        }

        /// <summary>셀을 처음으로 → /sim/reset_pose</summary>
        public void OnResetCell()
        {
            IControlCommands c = Commands;
            if (c == null) { Warn(); return; }
            c.ResetCell();
            m_PersonOn = false;
            Report("/sim/reset_pose");
        }

        /// <summary>경로 위 사람 세우기·치우기 → /sim/spawn_person</summary>
        public void OnTogglePerson()
        {
            IControlCommands c = Commands;
            if (c == null) { Warn(); return; }
            m_PersonOn = !m_PersonOn;
            c.SetPerson(m_PersonOn);
            Report("/sim/spawn_person  " + (m_PersonOn ? "세움" : "치움"));
        }

        void Report(string what)
        {
            if (m_Status != null) m_Status.text = "보냄: " + what;
            Debug.Log("[ToyFactory] " + what);
        }

        void Warn()
        {
            Debug.LogWarning("[ToyFactory] 관제 화면을 찾지 못했거나, 지금 붙은 데이터 소스가 " +
                "가짜 입력을 받지 않습니다. ROS 소스로 바꾼 뒤에는 실제 노드가 발행합니다.");
        }
    }
}
