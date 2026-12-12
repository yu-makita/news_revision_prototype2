import {describe,it,expect} from 'vitest';
import {savedTime,japanDateTime} from './time';
import {timestamp} from './learningTimeline';
describe('Japan time policy',()=>{
  it('treats offset-free dates and timestamps as JST',()=>{
    for(const text of ['2026-12-12T00:00:00','2026-12-12 00:00:00','2026-12-12'])expect(savedTime(text)?.toISOString()).toBe('2026-12-11T15:00:00.000Z');
    expect(timestamp('2026-12-12 00:00:00')).toBe(timestamp('2026-12-11T15:00:00Z'));
  });
  it('converts explicit offsets without reinterpreting the instant',()=>{
    expect(japanDateTime('2026-12-11T15:00:00Z')).toContain('2026/12/12 0:00:00');
    expect(savedTime('2026-12-12 00:00:00.123456+09')?.toISOString()).toBe('2026-12-11T15:00:00.123Z');
    expect(savedTime('2026-12-12T00:00:00+09:00')?.getTime()).toBe(savedTime('2026-12-12T00:00:00')?.getTime());
  });
  it('does not substitute zero for missing or invalid timestamps',()=>{
    for(const value of [null,'','invalid'])expect(savedTime(value)).toBeNull();
    expect(japanDateTime(null)).toBe('日時の記録なし');
  });
});
