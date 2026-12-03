/* 명세 1장의 12단계. 색은 화면(CSS)에서 owner 로 고릅니다. */

export type StepOwner = 'fr5' | 'limo' | 'system';

export type StepNo = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12;

export interface ProcessStep {
  readonly no: StepNo;
  readonly title: string;
  readonly ownerLabel: string;
  readonly owner: StepOwner;
}

export const STEPS: readonly ProcessStep[] = [
  { no: 1, title: '시작', ownerLabel: '작업자', owner: 'system' },
  { no: 2, title: '카드 인식', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 3, title: '키팅', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 4, title: '적재', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 5, title: '패킹', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 6, title: '자동 주행', ownerLabel: 'LIMO', owner: 'limo' },
  { no: 7, title: '도착 정지', ownerLabel: 'LIMO', owner: 'limo' },
  { no: 8, title: '뚜껑 열기', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 9, title: '물품 인식', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 10, title: '꼬챙이 꽂기', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 11, title: '반납·복귀', ownerLabel: 'FR5→LIMO', owner: 'limo' },
  { no: 12, title: '2라운드·완료', ownerLabel: '시스템', owner: 'system' },
];

export const stepOf = (no: StepNo): ProcessStep => STEPS[no - 1]!;

/*
 * 진행 바에 카드로 보여 주는 단계. 패킹(5)과 뚜껑 열기(8)는 추후 작업이라 뺐습니다.
 * 공정 사건과 타임라인 계산은 12단계 번호(StepNo)를 그대로 쓰므로 STEPS 는 지우지 않습니다.
 * 화면에 적는 번호는 보이는 카드 순서대로 1 부터 다시 매깁니다(shownNo).
 */
export const BAR_STEP_NOS: readonly StepNo[] = [
  1, 2, 3, 4,
  // 5, // 패킹
  6, 7,
  // 8, // 뚜껑 열기
  9, 10, 11, 12,
];

/** 화면에 적는 번호. 숨긴 단계는 null */
export const shownNo = (no: StepNo): number | null => {
  const index = BAR_STEP_NOS.indexOf(no);
  return index < 0 ? null : index + 1;
};

/** '5. 자동 주행' 처럼 번호를 붙인 이름. 숨긴 단계는 이름만 씁니다. */
export const stepName = (no: StepNo): string => {
  const shown = shownNo(no);
  return shown === null ? stepOf(no).title : `${shown}. ${stepOf(no).title}`;
};
