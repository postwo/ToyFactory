import { useVideoState } from '../../features/live';
import { useProcessServices } from '../../features/process';
import { useStore } from '../../shared/hooks/useStore';
import { cx } from '../../shared/lib/classNames';
import { useConnectionMonitor } from '../ConnectionContext';
import type { LinkHealth } from '../ConnectionMonitor';

const TEXT: Readonly<Record<LinkHealth, string>> = { up: '연결', down: '끊김', checking: '확인 중' };

/** 상단 바의 연결 요약. 로봇·Unity 는 연결 상태를 바로 보고, 메인 서버·AI 서버는 주기적으로 확인합니다. */
export function ConnectionSummary() {
  const { reception } = useProcessServices();
  const rosbridge = useStore(reception.connection);
  const unity = useVideoState();
  const servers = useStore(useConnectionMonitor().health);
  const links: ReadonlyArray<readonly [string, LinkHealth]> = [
    ['로봇', rosbridge === 'open' ? 'up' : rosbridge === 'closed' ? 'down' : 'checking'],
    ['Unity', unity === 'live' ? 'up' : unity === 'offline' || unity === 'stale' ? 'down' : 'checking'],
    ['메인 서버', servers.main],
    ['AI', servers.ai],
  ];
  return (
    <div className={cx('conn', links.some(([, health]) => health === 'down') && 'alert')} role="status" aria-live="polite">
      {links.map(([name, health]) => (
        <span key={name} className={cx('c', health)} title={`${name} ${TEXT[health]}`}>
          <i aria-hidden="true" />{name}{health === 'down' && ' 끊김'}
        </span>
      ))}
    </div>
  );
}
