import { describe, expect, it } from 'vitest';
import { DASH, fmtBytes, fmtDuration, fmtValue, isFixtureRun, shortRun } from '../lib/format';

describe('fmtValue', () => {
  it('never invents a value', () => {
    expect(fmtValue(null, 'V')).toBe(DASH);
    expect(fmtValue(undefined)).toBe(DASH);
    expect(fmtValue(Number.NaN, 'A')).toBe(DASH);
  });
  it('uses SI prefixes for physical units', () => {
    expect(fmtValue(0.302, 'V')).toBe('302 mV');
    expect(fmtValue(2.1e-7, 'A')).toBe('210 nA');
    expect(fmtValue(1.7, 's')).toBe('1.7 s');
  });
  it('renders fractions as percent', () => {
    expect(fmtValue(0.012, 'fraction')).toBe('1.2 %');
  });
});

describe('run ids', () => {
  it('shortens platform run ids and flags fixtures', () => {
    const id = '_fixture-finfet_n-pcnn_hard-20261201-120000-aaaaaaa';
    expect(shortRun(id)).toBe('pcnn_hard · aaaaaaa');
    expect(isFixtureRun(id)).toBe(true);
    expect(isFixtureRun('finfet_n-mlp-20261201-120000-0123abc')).toBe(false);
  });
});

describe('misc', () => {
  it('formats bytes and durations', () => {
    expect(fmtBytes(512)).toBe('512 B');
    expect(fmtBytes(2048)).toBe('2.0 KB');
    expect(fmtDuration(null)).toBe(DASH);
  });
});
