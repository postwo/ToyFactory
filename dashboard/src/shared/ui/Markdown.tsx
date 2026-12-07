import { Fragment, useMemo } from 'react';
import { MarkdownParser } from '../lib/MarkdownParser';

const parser = new MarkdownParser();

function Inline({ text }: { readonly text: string }) {
  return (
    <>
      {parser.inline(text).map((token, i) =>
        token.code ? <code key={i}>{token.text}</code> : <Fragment key={i}>{token.text}</Fragment>,
      )}
    </>
  );
}

/** HTML 주입 없이 React 요소로만 그리는 작은 마크다운 */
export function Markdown({ source }: { readonly source: string }) {
  const blocks = useMemo(() => parser.parse(source), [source]);
  return (
    <div className="md">
      {blocks.map((block, i) => {
        switch (block.type) {
          case 'heading':
            return <h4 key={i}><Inline text={block.text} /></h4>;
          case 'paragraph':
            return <p key={i}><Inline text={block.text} /></p>;
          case 'code':
            return <pre key={i} className={`md-code${block.lang ? ` lang-${block.lang}` : ''}`}><code>{block.text}</code></pre>;
          case 'list':
            return (
              <ul key={i}>
                {block.items.map((item, j) => <li key={j}><Inline text={item} /></li>)}
              </ul>
            );
        }
      })}
    </div>
  );
}
