import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import App from './App';
import {Fields} from './AdminConsole';
import {SERVICE_NAME,SERVICE_DESCRIPTION,brandLabel} from './brand';

describe('ShovelMe presentation',()=>{
  it('uses the new service name while booting',()=>{
    expect(renderToStaticMarkup(<App/>)).toContain('<h1>ShovelMe</h1>');
    expect(SERVICE_NAME).toBe('ShovelMe');
    expect(SERVICE_DESCRIPTION).toContain('しゃべルミー');
  });
  it('translates legacy admin labels without changing the stored object',()=>{
    const row={'My Avatar対話数':2,avatar_corrections:1,kind:'My Avatar訂正'};
    const before=JSON.stringify(row),html=renderToStaticMarkup(<Fields row={row}/>);
    expect(html).toContain('ShovelMe対話数');expect(html).toContain('ShovelMe 訂正数');
    expect(html).toContain('ShovelMe訂正');expect(html).not.toContain('My Avatar');
    expect(JSON.stringify(row)).toBe(before);
    expect(brandLabel('ニュース選択')).toBe('ニュース選択');
  });
  it('preserves participant originals and technical identifiers verbatim',()=>{
    const html=renderToStaticMarkup(<Fields row={{reason:'My Avatarについて本人が書いた原文',table:'app.avatar_conversations'}}/>);
    expect(html).toContain('My Avatarについて本人が書いた原文');
    expect(html).toContain('app.avatar_conversations');
  });
});
