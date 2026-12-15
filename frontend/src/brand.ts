export const SERVICE_NAME='ShovelMe';
export const SERVICE_DESCRIPTION='しゃべルミー：分身AIとの対話で、あなたらしさを掘り起こす。';

// Historical API event kinds and stored records retain their original identifiers.
export function brandLabel(label:string){return label.replaceAll('My Avatar',SERVICE_NAME)}
