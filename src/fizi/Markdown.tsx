import { Check, Copy } from 'lucide-react';
import { memo, useState, type ReactNode } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import { Link } from 'react-router-dom';
import rehypeHighlight from 'rehype-highlight';
import rehypeKatex from 'rehype-katex';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import 'katex/dist/katex.min.css';
import './fizi.css';

/** Run ids as written by the platform: <template>-<model>-<yyyymmdd>-<hhmmss>-<sha7>, fixtures prefixed "_fixture-". */
export const RUN_ID = /\b_?(?:fixture-)?[a-z0-9_]+-[a-z0-9_]+-\d{8}-\d{6}-[0-9a-f]{7}\b/g;
const RUN_ID_EXACT = /^_?(?:fixture-)?[a-z0-9_]+-[a-z0-9_]+-\d{8}-\d{6}-[0-9a-f]{7}$/;

/** Marks bare run ids (outside code) as code so their provenance stays visible; normalises \( \) and \[ \] math. */
export function prepare(md: string): string {
  return md
    .split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/g)
    .map((part, i) => {
      if (i % 2 === 1) return part;
      return part
        .replace(/\\\[([\s\S]+?)\\\]/g, (_, m) => `$$${m}$$`)
        .replace(/\\\((.+?)\\\)/g, (_, m) => `$${m}$`)
        .replace(RUN_ID, (id, offset: number, whole: string) => {
          // Skip ids that are already part of a markdown link target or text.
          const before = whole.slice(Math.max(0, offset - 2), offset);
          if (before.endsWith('](') || before.endsWith('/')) return id;
          return `\`${id}\``;
        });
    })
    .join('');
}

function CodeBlock({ children, className }: { children?: ReactNode; className?: string }) {
  const [copied, setCopied] = useState(false);
  const lang = /language-(\w+)/.exec(className ?? '')?.[1];
  const text = extractText(children);
  return (
    <div className="group relative">
      <div className="absolute top-1.5 right-1.5 flex items-center gap-1.5">
        {lang && <span className="font-mono text-[10px] text-mute/80">{lang}</span>}
        <button
          type="button"
          className="fizi-icon h-6 w-6 opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100"
          onClick={() => {
            void navigator.clipboard?.writeText(text);
            setCopied(true);
            window.setTimeout(() => setCopied(false), 1200);
          }}
          aria-label="Copy code"
        >
          {copied ? <Check size={12} /> : <Copy size={12} />}
        </button>
      </div>
      <code className={className}>{children}</code>
    </div>
  );
}

function extractText(node: ReactNode): string {
  if (node === null || node === undefined || typeof node === 'boolean') return '';
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(extractText).join('');
  if (typeof node === 'object' && 'props' in node) return extractText((node as { props: { children?: ReactNode } }).props.children);
  return '';
}

const components: Components = {
  a({ href, children }) {
    if (href?.startsWith('/')) return <Link to={href}>{children}</Link>;
    return (
      <a href={href} target="_blank" rel="noreferrer noopener">
        {children}
      </a>
    );
  },
  code({ className, children }) {
    const text = extractText(children);
    const block = /language-/.test(className ?? '') || text.includes('\n');
    if (block) return <CodeBlock className={className}>{children}</CodeBlock>;
    if (RUN_ID_EXACT.test(text.trim())) return <code title="Run id">{text}</code>;
    return <code className={className}>{children}</code>;
  },
  table({ children }) {
    return (
      <div className="overflow-x-auto">
        <table>{children}</table>
      </div>
    );
  },
};

/** Fizi's Markdown: GFM tables, KaTeX math, highlighted code, run-id links. No raw HTML is rendered. */
export const Markdown = memo(function Markdown({ text }: { text: string }) {
  return (
    <div className="prose-fizi">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, [remarkMath, { singleDollarTextMath: true }]]}
        rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: 'ignore' }], [rehypeHighlight, { detect: false, ignoreMissing: true }]]}
        components={components}
        urlTransform={(url) => (/^(https?:|mailto:|\/)/i.test(url) ? url : '')}
      >
        {prepare(text)}
      </ReactMarkdown>
    </div>
  );
});
