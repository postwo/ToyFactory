export type MarkdownBlock =
  | { readonly type: 'heading'; readonly text: string }
  | { readonly type: 'paragraph'; readonly text: string }
  | { readonly type: 'list'; readonly items: readonly string[] }
  | { readonly type: 'code'; readonly lang: string; readonly text: string };

export type InlineToken = { readonly code: boolean; readonly text: string };

/** LLM 응답에 쓰는 작은 마크다운 부분집합(제목, 문단, 목록, 코드 블록, 인라인 코드)만 해석합니다. */
export class MarkdownParser {
  parse(source: string): MarkdownBlock[] {
    const blocks: MarkdownBlock[] = [];
    let list: string[] | null = null;
    const flush = () => {
      if (list) blocks.push({ type: 'list', items: list });
      list = null;
    };
    let code: { lang: string; lines: string[] } | null = null;
    for (const line of source.split('\n')) {
      const fence = /^```(\S*)/.exec(line);
      if (code) {
        if (fence) {
          blocks.push({ type: 'code', lang: code.lang, text: code.lines.join('\n') });
          code = null;
        } else {
          code.lines.push(line);
        }
        continue;
      }
      if (fence) {
        flush();
        code = { lang: fence[1], lines: [] };
        continue;
      }
      if (line.startsWith('- ')) {
        (list ??= []).push(line.slice(2));
        continue;
      }
      flush();
      if (/^#+ /.test(line)) blocks.push({ type: 'heading', text: line.replace(/^#+ /, '') });
      else if (line.trim()) blocks.push({ type: 'paragraph', text: line });
    }
    flush();
    // 닫히지 않은 코드 블록도 버리지 않는다
    if (code) blocks.push({ type: 'code', lang: code.lang, text: code.lines.join('\n') });
    return blocks;
  }

  inline(text: string): InlineToken[] {
    return text
      .split(/`([^`]+)`/)
      .map((part, i) => ({ code: i % 2 === 1, text: part }))
      .filter((token) => token.text.length > 0);
  }
}
