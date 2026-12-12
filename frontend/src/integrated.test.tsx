import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {articleUrl} from './NewsMode';
import {Fields,dateLabel} from './AdminConsole';
describe('integrated presentation boundaries',()=>{
  it('allows article links only with ordinary http(s) URLs',()=>{
    expect(articleUrl('https://example.test/news')).toBe('https://example.test/news');
    for(const url of ['javascript:alert(1)','data:text/html,bad','file:///secret','https://user:pass@example.test/','/relative'])expect(articleUrl(url)).toBeUndefined();
  });
  it('renders unknown stored counts distinctly from zero and escapes record content',()=>{
    const html=renderToStaticMarkup(<Fields row={{news_recommendations:0,completed_usage:null,reason:'<script>bad</script>'}}/>);
    expect(html).toContain('ニュース推薦・提示回数');expect(html).toContain('>0<');expect(html).toContain('未保存／集計対象なし');expect(html).toContain('&lt;script&gt;');expect(html).not.toContain('<script>');
  });
  it('always interprets naive timestamps in Japan and shows only Japan time',()=>{
    expect(dateLabel('2026-12-10T00:00:00')).toContain('0:00:00');
    expect(dateLabel('2026-12-10T00:00:00Z')).toContain('9:00:00');
    const html=renderToStaticMarkup(<Fields row={{created_at:'2026-12-10T00:00:00Z',saved_record:[{updated_at:'2026-12-10T00:00:00Z'}]}}/>);expect(html).toContain('JST');expect(html).not.toContain('保存値');expect(html).not.toContain('UTC');expect(html).not.toContain('00:00:00Z');
  });
});
