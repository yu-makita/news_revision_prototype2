/** UI policy: offset-free timestamps are Japan time, regardless of device zone. */
export const JAPAN_TIME_ZONE='Asia/Tokyo';
export function savedTime(value:unknown):Date|null{
  if(typeof value!=='string'||!/^\d{4}-\d\d-\d\d(?:[T ]|$)/.test(value))return null;
  let source=value.trim().replace(' ','T').replace(/(\.\d{3})\d+/,'$1');
  if(/^\d{4}-\d\d-\d\d$/.test(source))source+='T00:00:00';
  source=source.replace(/([+-]\d{2})$/,'$1:00');
  if(!/(Z|[+-]\d{2}:?\d{2})$/i.test(source))source+='+09:00';
  const parsed=new Date(source);return Number.isFinite(parsed.getTime())?parsed:null;
}
export function japanDateTime(value:unknown,fallback='日時の記録なし'){
  const parsed=savedTime(value);
  return parsed?new Intl.DateTimeFormat('ja-JP',{timeZone:JAPAN_TIME_ZONE,dateStyle:'short',timeStyle:'medium'}).format(parsed)+' JST':fallback;
}
export const isTimeField=(key:string)=>key.endsWith('_at')||key.endsWith('_at_raw')||['timestamp','datetime'].includes(key);
