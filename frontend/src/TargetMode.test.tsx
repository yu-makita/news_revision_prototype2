import {expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import TargetMode,{nextMode} from './TargetMode';
it('cycles off to normal to company to off without an independent boolean',()=>{expect(nextMode('off')).toBe('normal');expect(nextMode('normal')).toBe('onishi');expect(nextMode('onishi')).toBe('off')});
it('has explicit labels and keyboard-operable button semantics for all states',()=>{for(const [value,state] of [['off','false'],['normal','true'],['onishi','mixed']] as const){const html=renderToStaticMarkup(<TargetMode userId="P9001" value={value} onChange={()=>{}}/>);expect(html).toContain('role="checkbox"');expect(html).toContain(`aria-checked="${state}"`);expect(html).toContain('type="button"');expect(html).toContain('P9001')}});
