/** Replaces the English labels of a figure by the French ones of ./figures/labels. */
import { labels, patterns, same } from './figures/labels';

export function translateArt(html: string, n: number) {
  return html.replace(/>([^<>]+)</g, (all, text: string) => {
    const s = text.trim().replaceAll('&#39;', '\u2019').replaceAll('&#34;', '"').replaceAll('&quot;', '"').replaceAll('&amp;', '&').replaceAll('&lt;', '<').replaceAll('&gt;', '>');
    if (!s || same.test(s)) return all;
    const [before, after] = [text.match(/^\s*/)![0], text.match(/\s*$/)![0]];
    const wrap = (t: string) => `>${before}${t}${after}<`;
    if (!/[A-Za-z%]/.test(s)) return wrap(s.replace(/(\d),(\d{3})/g, '$1\u202f$2').replace(/(\d)\.(\d)/g, '$1,$2'));
    const p = patterns.find(([re]) => re.test(s));
    const t = labels[s] ?? (p && s.replace(p[0], p[1]));
    if (t === undefined) throw new Error(`Figure ${n}: no French label for "${s}"`);
    return wrap(t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/ (%|°C|:)/g, '\u00a0$1'));
  });
}
