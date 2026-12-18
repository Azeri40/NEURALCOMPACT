import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { Markdown, prepare } from '../fizi/Markdown';

const RUN = '_fixture-finfet_n-pcnn_hard-20261201-120000-aaaaaaa';

describe('prepare', () => {
  it('marks bare run ids as code and leaves ids already in code', () => {
    const out = prepare(`See ${RUN} and \`${RUN}\``);
    expect(out).toBe(`See \`${RUN}\` and \`${RUN}\``);
    expect(out).toContain(`\`${RUN}\``);
  });
  it('normalises LaTeX delimiters', () => {
    expect(prepare('\\(V_{th}\\) and \\[I_d = k\\]')).toBe('$V_{th}$ and $$I_d = k$$');
  });
});

describe('<Markdown>', () => {
  it('renders math, code and tables, and drops unsafe links', () => {
    const md = [
      'Inline $V_{th}$ math.',
      '',
      '```python',
      'print(1)',
      '```',
      '',
      '| a | b |',
      '|---|---|',
      '| 1 | 2 |',
      '',
      '[bad](javascript:alert(1)) [ok](https://example.org)',
    ].join('\n');
    const { container } = render(
      <MemoryRouter>
        <Markdown text={md} />
      </MemoryRouter>,
    );
    expect(container.querySelector('.katex')).not.toBeNull();
    expect(container.querySelector('pre code')?.textContent).toContain('print(1)');
    expect(container.querySelector('table')).not.toBeNull();
    const hrefs = Array.from(container.querySelectorAll('a')).map((a) => a.getAttribute('href') ?? '');
    expect(hrefs.some((h) => h.startsWith('javascript:'))).toBe(false);
  });
});
