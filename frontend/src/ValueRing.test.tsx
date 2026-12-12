import {it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import ValueRing from './ValueRing';
import type {Profile} from './api';
it('uses the provided selection for both ring and full learning rows including zero and missing',()=>{
 const profiles=[{value:'博愛',score:80,learning:62.38},{value:'権力',score:50,learning:0}] as Profile[];
 const html=renderToStaticMarkup(<ValueRing profiles={profiles} selected="博愛" onSelect={()=>{}}/>);
 expect(html).toContain('aria-label="博愛を選択" aria-pressed="true"');expect(html).toContain('aria-label="博愛の学習度を選択" aria-pressed="true"');expect(html).toContain('62.38%');expect(html).toContain('>0%</span>');expect(html).toContain('データなし');expect(html.match(/class="value-learning-row/g)?.length).toBe(10);expect(html).not.toContain('disabled');
});
