import type { Notice } from './notices';

export function NoticeList({ notices }: { readonly notices: readonly Notice[] }) {
  if (!notices.length) return null;
  return (
    <ul className="p-notices">
      {notices.map((notice) => (
        <li key={notice.text} className={notice.level} role={notice.level === 'alert' ? 'alert' : 'status'}>{notice.text}</li>
      ))}
    </ul>
  );
}
