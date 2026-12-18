import { describe, expect, it } from 'vitest';
import { createSseParser } from '../fizi/api';

describe('createSseParser', () => {
  it('parses named events split across arbitrary chunks', () => {
    const events: [string, string][] = [];
    const feed = createSseParser((n, d) => events.push([n, d]));
    const stream = 'event: meta\ndata: {"id":"m1"}\n\nevent: delta\ndata: {"text":"Hel"}\n\n: keep-alive\n\nevent: delta\r\ndata: {"text":"lo"}\r\n\r\nevent: done\ndata: {}\n\n';
    for (let i = 0; i < stream.length; i += 7) feed(stream.slice(i, i + 7));
    expect(events).toEqual([
      ['meta', '{"id":"m1"}'],
      ['delta', '{"text":"Hel"}'],
      ['delta', '{"text":"lo"}'],
      ['done', '{}'],
    ]);
  });

  it('joins multi-line data and defaults the event name', () => {
    const events: [string, string][] = [];
    const feed = createSseParser((n, d) => events.push([n, d]));
    feed('data: line one\ndata: line two\n\n');
    expect(events).toEqual([['message', 'line one\nline two']]);
  });

  it('waits for the blank line before emitting', () => {
    const events: string[] = [];
    const feed = createSseParser((n) => events.push(n));
    feed('event: delta\ndata: {"text":"x"}\n');
    expect(events).toEqual([]);
    feed('\n');
    expect(events).toEqual(['delta']);
  });
});
