/* 카드 그림과 비슷한 물품 아이콘 10종(명세 4장). 이름은 옆의 글자로 알려 주므로 장식으로 둡니다. */
import type { FruitId } from '../domain/events';

const dots = (color: string) => [[11, 13], [20, 12], [15, 19], [23, 20], [10, 22], [18, 26]]
  .map(([cx, cy]) => <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r="1.1" fill={color} />);

const STAR = '16,2 20,12 31,12.5 22.5,19.5 25.5,30 16,24 6.5,30 9.5,19.5 1,12.5 12,12';

const SHAPES: Readonly<Record<FruitId, JSX.Element>> = {
  // 파랑 원, 아래쪽 진보라 띠
  blueberry: <><circle cx="16" cy="16" r="14" fill="#7f96b2" /><path d="M5 24.7h22a14 14 0 0 1-22 0z" fill="#5a3550" /></>,
  // 연노랑 원, 가운데 진노랑
  lemon: <><circle cx="16" cy="16" r="13" fill="#f2e27a" stroke="#e2cc4f" strokeWidth="2" /><circle cx="16" cy="16" r="4.5" fill="#d9b640" /></>,
  // 연두 오각별, 안쪽 밝은 연두
  starfruit: <><polygon points={STAR} fill="#a8cf5a" /><circle cx="16" cy="17" r="6.5" fill="#e4efb4" /><circle cx="16" cy="17" r="1.5" fill="#6b5a2a" /></>,
  // 연보라 원
  grape: <circle cx="16" cy="16" r="14" fill="#9b86c9" />,
  // 노랑 사다리꼴(위가 넓음), 세로 줄무늬
  pineapple: <><path d="M2 4h28l-5 25H7z" fill="#d9be2e" /><path d="M9 4l2 25M16 4v25M23 4l-2 25" stroke="#b89f1f" strokeWidth="1.2" fill="none" /></>,
  // 흰 정사각, 검은 테두리와 점
  dragonfruit: <><rect x="3" y="3" width="26" height="26" rx="2" fill="#fff" stroke="#333" strokeWidth="1.5" />{dots('#333')}</>,
  // 분홍 딸기 모양, 아래 연두 띠
  strawberry: <><path d="M16 3c8 0 12 9 12 15s-5 11-12 11S4 24 4 18 8 3 16 3z" fill="#d9748f" /><path d="M5.2 23h21.6c-2 3.7-6 6-10.8 6s-8.8-2.3-10.8-6z" fill="#7daa4a" /></>,
  // 주황 반원, 방사형 줄무늬
  orange: <><path d="M2 24a14 14 0 0 1 28 0z" fill="#e98c3e" /><path d="M16 24L5 15M16 24L10.5 11.5M16 24V10M16 24l5.5-12.5M16 24l11-9" stroke="#f6c08f" strokeWidth="1.2" /></>,
  // 빨강 원과 검은 점, 위쪽 진한 띠
  watermelon: <><circle cx="16" cy="16" r="14" fill="#d9454b" /><path d="M6.5 5.7a14 14 0 0 1 19 0z" fill="#7a2430" />{dots('#4a1414')}</>,
  // 연두 역삼각형, 위쪽 흰 무늬
  kiwi: <><path d="M2 4h28L16 30z" fill="#a8cf5a" /><circle cx="16" cy="12" r="4.5" fill="#f4f7e6" /></>,
};

export function FruitIcon({ fruit }: { readonly fruit: FruitId }) {
  return <svg className="p-fruit" width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">{SHAPES[fruit]}</svg>;
}
