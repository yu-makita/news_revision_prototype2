import {describe,it,expect} from 'vitest';
import {generationFailure} from './generationFailure';
describe('safe generation failure messages',()=>{
  it('explains the failed slot and actionable reason',()=>{
    expect(generationFailure({error_code:'model_rate_limited',failed_slot:2})).toContain('2件目');
    expect(generationFailure({error_code:'model_rate_limited'})).toContain('利用上限');
    expect(generationFailure({error_code:'memory_reference_invalid'})).toContain('記憶参照ID');
  });
  it('does not render arbitrary server exception strings or old unsupported fields',()=>{
    expect(generationFailure({error_code:'SECRET token'})).not.toContain('SECRET');
    expect(generationFailure({error_code:'generation_failed',failed_slot:10})).not.toContain('10件目');
    expect(generationFailure(null)).toBe('');
  });
});
