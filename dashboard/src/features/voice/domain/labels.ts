/** 화면과 답 문장에 쓰는 이름 */
// 로봇·AI 서버와 같은 파일을 읽어, 과일·AI 이름을 두 곳에서 따로 고치지 않게 합니다 (vite.config.ts 의 fs.allow).
import assistant from '../../../../../ros/src/glr_bringup/config/assistant.json';
import names from '../../../../../ros/src/glr_bringup/config/fruit_names.json';
import type { FruitId } from '../../process';
import type { OrderState } from './types';

export const ASSISTANT_NAME: string = assistant.name;

export const FRUIT_NAMES: Readonly<Record<FruitId, string>> = names;

export const STATE_NAMES: Readonly<Record<OrderState, string>> = {
  CREATED: '시작 전', RUNNING: '진행 중', PAUSED: '일시정지', DONE: '완료', FAILED: '실패', ABORTED: '중단',
};

const SKILL_NAMES: Readonly<Record<string, string>> = {
  wait_arrival: 'LIMO 도착 대기', detect_box: '박스 찾기', open_lid: '뚜껑 열기', scan: '과일 찾기', pick: '과일 집기',
  reinspect: '다시 확인', insert_skewer: '꼬챙이에 꽂기', close_lid: '뚜껑 닫기', release: 'LIMO 보내기',
};

/** 말로 할 때의 표현 */
const SKILL_DOING: Readonly<Record<string, string>> = {
  wait_arrival: 'LIMO가 오기를 기다리는', detect_box: '박스를 찾는', open_lid: '뚜껑을 여는', scan: '과일을 찾는', pick: '과일을 집는',
  reinspect: '과일을 다시 확인하는', insert_skewer: '꼬챙이에 꽂는', close_lid: '뚜껑을 닫는', release: 'LIMO를 보내는',
};

export const skillName = (skill: string | null): string => (skill ? SKILL_NAMES[skill] ?? skill : '');

export const skillDoing = (skill: string | null): string => (skill ? SKILL_DOING[skill] ?? skill : '작업하는');

/** "수박, 키위, 레몬" — 번호를 붙이지 않아야 읽을 때 매끄럽게 이어집니다. 번호는 화면의 과일 줄에 있습니다. */
export const fruitList = (fruits: readonly FruitId[]): string => fruits.map((f) => FRUIT_NAMES[f]).join(', ');
