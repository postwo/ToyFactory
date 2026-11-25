import { sleep } from '../../../shared/lib/math';
import { FIX_REQUEST } from '../model/prompts';
import type { RunRecord } from '../model/RunRecord';
import type { AnalysisResult, ClaudeReply } from '../model/types';
import { TimedBackend, type AnalysisBackend, type Timed } from './AnalysisBackend';

/** 저장된 응답을 실제처럼 시간을 두고 재생합니다. */
export class DemoBackend extends TimedBackend implements AnalysisBackend {
  /** 기록된 응답 시간보다 빨리 재생하는 비율 */
  private static readonly PLAYBACK = 0.6;
  private static readonly FALLBACK_ESCALATE_MS = 2000;
  private static readonly OLLAMA_CHAT_MS = 1800;
  private static readonly CLAUDE_CHAT_MS = 2600;
  private static readonly APPROVE_MS = 3000;

  async analyze(run: RunRecord): Promise<Timed<AnalysisResult>> {
    const demo = run.data.demo;
    if (!demo) throw new Error('시연 응답이 없는 실행입니다');
    const { ms, out } = demo;
    await sleep(ms * DemoBackend.PLAYBACK);
    return { value: out, ms };
  }

  async escalate(run: RunRecord): Promise<Timed<ClaudeReply>> {
    const scripted = run.data.demo?.claude;
    const ms = scripted?.ms ?? DemoBackend.FALLBACK_ESCALATE_MS;
    await sleep(ms * DemoBackend.PLAYBACK);
    return {
      value: scripted ?? { session: 'demo', md: '## 원인\n요약만으로는 확정할 근거가 부족합니다. `frames/`와 rosbag 원본을 함께 봐야 합니다.' },
      ms,
    };
  }

  askOllama(run: RunRecord): Promise<Timed<string>> {
    return this.timed(async () => {
      await sleep(DemoBackend.OLLAMA_CHAT_MS);
      return run.data.demo?.chat
        ?? '요약에는 조도 값이 기록되어 있지 않습니다. /perception_stats의 input_fps는 20–24 s 구간에도 28 fps로 일정해서 카메라 자체 문제는 아닌 것으로 보입니다. 확신도는 낮습니다.';
    });
  }

  askClaude(run: RunRecord, question: string): Promise<Timed<ClaudeReply>> {
    return this.timed(async () => {
      await sleep(DemoBackend.CLAUDE_CHAT_MS);
      const session = run.session ?? 'demo';
      if (FIX_REQUEST.test(question)) {
        return {
          session, plan: true,
          md: '## 수정 계획\n- `config/sim.yaml`의 `line_hue_low`를 55 → 35로 되돌림\n- `CLAUDE.md` 규칙대로 정지 처리·우선순위 코드는 건드리지 않음\n- 수정 후 `make check` 실행, S6 3회 재검증',
        };
      }
      return {
        session,
        md: '`frames/0003.jpg`를 보면 라인은 화면 중앙에 있지만 마스크 결과에서 빠져 있습니다. 조명 문제였다면 화면 전체가 어두워야 하는데 밝기는 직전 실행과 같습니다. 그래서 `LINE_THRESHOLD`로 봅니다.',
      };
    });
  }

  async approvePlan(run: RunRecord): Promise<Timed<ClaudeReply>> {
    await sleep(DemoBackend.APPROVE_MS);
    return {
      value: { session: run.session ?? 'demo', md: '## 수정 완료\n- `config/sim.yaml` 1줄 변경\n- `make check` 통과 · S6 3회 합격 (`runs/2026-10-27_021900_s6/`)' },
      ms: DemoBackend.APPROVE_MS,
    };
  }
}
