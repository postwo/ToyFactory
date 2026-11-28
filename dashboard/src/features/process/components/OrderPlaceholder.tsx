import './process.css';

const GATES = ['패킹 틈', '뚜껑 기울기', '도착 정지 오차', '물품 매칭'] as const;

/** 주문 카드와 품질 게이트 자리(명세 3-2). 내용은 다음 작업에서 채웁니다. */
export function OrderPlaceholder() {
  return (
    <div className="process">
      <section className="p-card p-panel">
        <h3>주문 카드 <small>준비 중</small></h3>
        <p className="p-empty">—</p>
      </section>
      <section className="p-card p-panel">
        <h3>품질 게이트 <small>준비 중</small></h3>
        <ul className="p-rows">
          {GATES.map((gate) => <li key={gate}><span>{gate}</span><code>—</code><b>대기</b></li>)}
        </ul>
      </section>
    </div>
  );
}
