import type { BannerView } from '../domain/viewModel';

export function StateBanner({ banner, replaying = false }: { readonly banner: BannerView; readonly replaying?: boolean }) {
  return (
    <section className={`p-banner kind-${banner.kind}`} aria-live="polite" aria-label="현재 상태">
      <div className="p-banner-main">
        <span>현재 상태</span>
        <h2>{banner.title}</h2>
        <code>{banner.code}</code>
        {banner.next && <p><span aria-hidden="true">→</span> {banner.next}</p>}
      </div>
      {banner.voice && (
        <div className="p-voice">
          <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
            <path d="M3 8h4l5-4v14l-5-4H3z" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
            <path d="M15 7.5a5 5 0 0 1 0 7M17.5 5a8.5 8.5 0 0 1 0 12" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
          <q>{banner.voice}</q>
          {replaying && <small>그때 나간 음성 안내 · 재현 중에는 소리 꺼짐</small>}
        </div>
      )}
    </section>
  );
}
