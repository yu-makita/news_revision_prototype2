import {it,expect} from 'vitest';
import {timeline,learning,timestamp} from './learningTimeline';
import type {LearningEvent,Profile} from './api';
const p=(n:unknown,version='evidence-coverage-2')=>({learning:n,learning_version:version}) as Profile;
const e=(id:string,n:unknown,time:string,version='evidence-coverage-2',value='自主性'):LearningEvent=>({source_id:id,value,before:p(65),after:p(n,version),created_at:time,evidence:{kind:'correction',text:'本人の訂正',confirmation_id:'batch-'+id},active:true});
it('uses saved 68.75 and 62.38 values and selects the correct value, never another zero series',()=>{
 const rows=[e('a',68.75,'2026-12-10T00:00:00Z'),e('b',62.38,'2026-12-10T00:00:00Z','evidence-coverage-2','博愛'),e('c',0,'2026-12-10T00:00:00Z','evidence-coverage-2','権力')];
 expect(timeline(rows,'自主性').points.map(p=>p.learning)).toEqual([68.75]);expect(timeline(rows,'博愛').points[0].learning).toBe(62.38);expect(timeline(rows,'権力').points[0].learning).toBe(0);
});
it('missing, null, strings, nonfinite and uncomputed are not zero',()=>{for(const v of [null,undefined,'0',NaN,Infinity,-1,101])expect(learning(p(v))).toBeNull();expect(learning(p(0))).toBe(0)});
it('sorts by timestamp, keeps equal values and separates old/new versions and gaps',()=>{
 const rows=[e('d',68.75,'2026-12-10T03:00:00Z'),e('a',20,'2026-12-09T00:00:00Z','legacy-1'),e('c',null,'2026-12-10T02:00:00Z'),e('b',68.75,'2026-12-10T01:00:00Z'),e('f',68.75,'2026-12-10T04:00:00Z')];
 const r=timeline(rows,'自主性');expect(r.points.map(p=>p.event.source_id)).toEqual(['a','b','d','f']);expect(r.segments.map(s=>s.map(p=>p.event.source_id))).toEqual([['a'],['b'],['d','f']]);
});
it('parses PostgreSQL timestamps across browsers, missing dates never become epoch zero',()=>{expect(timestamp('2026-12-10 07:54:27.218015+00')).toBe(Date.parse('2026-12-10T07:54:27.218Z'));expect(Number.isNaN(timestamp(undefined as unknown as string))).toBe(true)});
it('one confirmation with two feedback records and ten values counts only once',()=>{
 const a=p(10),b=p(20),c=p(25);
 const rows=Array.from({length:10},(_,i)=>[({...e('a',20,'2026-12-10T01:00:00Z','evidence-coverage-2',i?'value'+i:'自主性'),before:a,after:b,evidence:{kind:'correction',text:'訂正',confirmation_id:'batch'}}),({...e('b',25,'2026-12-10T01:00:00Z','evidence-coverage-2',i?'value'+i:'自主性'),before:b,after:c,evidence:{kind:'affirmation',text:'肯定',confirmation_id:'batch'}})]).flat();
 const t=timeline(rows.reverse(),'自主性');expect(t.total).toBe(1);expect(t.points).toHaveLength(1);expect(t.rows[0].members).toHaveLength(2);expect(t.rows[0].before?.learning).toBe(10);expect(t.rows[0].after?.learning).toBe(25);expect(t.rows[0].confirmed).toBe(true);
});
it('same-day confirmations stay separate and unknown legacy confirmations are not guessed',()=>{
 const rows=[{...e('old',10,'2026-12-10T01:00:00Z'),evidence:{kind:'correction',text:'old'}},{...e('a',20,'2026-12-10T01:00:01Z'),evidence:{kind:'correction',text:'a',confirmation_id:'one'}},{...e('b',30,'2026-12-10T01:00:01Z'),evidence:{kind:'affirmation',text:'b',confirmation_id:'two'}}];
 const t=timeline(rows,'自主性');expect(t.rows.map(r=>r.number)).toEqual([0,1,2]);expect(t.rows.map(r=>r.confirmed)).toEqual([false,true,true]);expect(t.total).toBe(2);expect(t.points).toHaveLength(2);
});
it('count mode supports missing dates without supplying zero and time mode excludes them',()=>{
 const rows=[e('a',68.75,'unknown'),e('b',null,'2026-12-10T01:00:00Z')];
 expect(timeline(rows,'自主性').points.map(r=>r.learning)).toEqual([68.75]);
});
it('intervening unrelated updates cannot be attributed to a single confirmation',()=>{
 const rows=[{...e('a',20,'2026-12-10T01:00:00Z'),before:p(10),evidence:{kind:'correction',text:'a',confirmation_id:'one'}},{...e('b',30,'2026-12-10T01:00:00Z'),before:p(25),evidence:{kind:'affirmation',text:'b',confirmation_id:'one'}}];
 const t=timeline(rows,'自主性');expect(t.total).toBe(1);expect(t.rows[0].complete).toBe(false);expect(t.points).toHaveLength(0);expect(t.rows[0].members).toHaveLength(2);
});
