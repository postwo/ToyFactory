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
  { no: 4, title: '패킹', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 5, title: '적재', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 6, title: '자동 주행', ownerLabel: 'LIMO', owner: 'limo' },
  { no: 7, title: '도착 정지', ownerLabel: 'LIMO', owner: 'limo' },
  { no: 8, title: '뚜껑 열기', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 9, title: '물품 인식', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 10, title: '꼬챙이 꽂기', ownerLabel: 'FR5', owner: 'fr5' },
  { no: 11, title: '반납·복귀', ownerLabel: 'FR5→LIMO', owner: 'limo' },
  { no: 12, title: '2라운드·완료', ownerLabel: '시스템', owner: 'system' },
];

export const stepOf = (no: StepNo): ProcessStep => STEPS[no - 1]!;
