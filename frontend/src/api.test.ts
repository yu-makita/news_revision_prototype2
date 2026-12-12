import {describe,it,expect,vi,afterEach} from 'vitest';
import {api,setCsrf,ApiError,jstDate} from './api';
afterEach(()=>vi.unstubAllGlobals());
describe('private API requests',()=>{
  it('uses same-origin cookies, CSRF and no browser HTTP cache',async()=>{
    const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({ok:true})});vi.stubGlobal('fetch',fetch);setCsrf('synthetic-csrf');
    await api('/conversations/c/corrections','POST',{text:'本人の言葉'});
    expect(fetch.mock.calls[0][0]).toBe('/api/conversations/c/corrections');
    expect(fetch.mock.calls[0][1]).toMatchObject({credentials:'same-origin',cache:'no-store',headers:{'X-CSRF-Token':'synthetic-csrf'}});
  });
  it('does not send authentication tokens in URLs',async()=>{const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>[]});vi.stubGlobal('fetch',fetch);await api('/values');expect(fetch.mock.calls[0][0]).toBe('/api/values')});
  it('reports server authorization failures',async()=>{vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:false,status:403,json:async()=>({detail:'管理者権限が必要です。'})}));await expect(api('/admin/users')).rejects.toBeInstanceOf(ApiError)});
  it('uses JST dates at the UTC boundary',()=>{expect(jstDate(new Date('2026-12-08T20:00:00Z'))).toBe('2026-12-09')});
});
