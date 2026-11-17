export type MarkdownBlock =
  | { readonly type: 'heading'; readonly text: string }
  | { readonly type: 'paragraph'; readonly text: string }
  | { readonly type: 'list'; readonly items: readonly string[] };

export type InlineToken = { readonly code: boolean; readonly text: string };

/** LLM 응답에 쓰는 작은 마크다운 부분집합(제목, 문단, 목록, 인라인 코드)만 해석합니다. */
export class MarkdownParser {
  parse(source: string): MarkdownBlock[] {
    const blocks: MarkdownBlock[] = [];
    let list: string[] | null = null;
    const flush = () => {
      if (list) blocks.push({ type: 'list', items: list });
      list = null;
    };
    for (const line of source.split('\n')) {
      if (line.startsWith('- ')) {
        (list ??= []).push(line.slice(2));
        continue;
      }
      flush();
      if (/^#+ /.test(line)) blocks.push({ type: 'heading', text: line.replace(/^#+ /, '') });
      else if (line.trim()) blocks.push({ type: 'paragraph', text: line });
    }
    flush();
    return blocks;
  }

  inline(text: string): InlineToken[] {
    return text
      .split(/`([^`]+)`/)
      .map((part, i) => ({ code: i % 2 === 1, text: part }))
      .filter((token) => token.text.length > 0);
  }
}
