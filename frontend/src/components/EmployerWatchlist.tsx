import { useState } from 'react';
import { Building2, ChevronDown, RefreshCw, Trash2 } from 'lucide-react';
import { apiJson } from '../services/api';
import { useLanguage } from '../contexts/LanguageContext';

type Board = { id: number; provider: string; slug: string; label: string; last_success: number;
  agency?: boolean | null; next_scan: number; source_url: string; stale: boolean; retry_at: number;
  last_checked: number; busy: boolean; paused: boolean; status: string; found: number; matched: number };

export function parseBoards(csv: string, fallback: string) {
  return csv.trim().split(/\r?\n/).filter(s => s.trim() && !/^provider,slug/i.test(s)).map(line => {
    const parts = line.split(',').map(s => s.trim());
    if (parts.length === 1) return { provider: fallback, slug: parts[0], label: '' };
    const [provider, slug, ...label] = parts;
    return { provider, slug, label: label.join(', ').replace(/^"|"$/g, '') };
  });
}

export function EmployerWatchlist({ reload }: { reload: () => void }) {
  const { lang } = useLanguage();
  const ka = lang === 'ka';
  const [open, setOpen] = useState(false);
  const [boards, setBoards] = useState<Board[]>([]);
  const [source, setSource] = useState('greenhouse');
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const preview = parseBoards(input, source);
  const date = (s: number) => s ? new Date(s * 1000).toLocaleString(ka ? 'ka-GE' : 'en-GB') : '—';
  async function run(path = '', method = 'GET', body?: unknown) {
    setBusy(true);
    setMessage('');
    try {
      if (method !== 'GET') {
        const result = await apiJson<{ added?: number }>('/boards' + path, { method, body });
        if (result.added !== undefined) {
          setInput('');
          setMessage(ka ? `დაემატა ${result.added} · გამოტოვებულია ${preview.length-result.added}` :
            `Added ${result.added} · Skipped ${preview.length-result.added} duplicates`);
        }
        if (path.endsWith('/refresh')) reload();
      }
      setBoards(await apiJson<Board[]>('/boards'));
    } catch (err) { setMessage(err instanceof Error ? err.message : 'Request failed'); }
    finally { setBusy(false); }
  }
  const btn = 'rounded-lg px-3 py-2 text-xs font-semibold bg-slate-800 text-slate-200 hover:bg-slate-700 disabled:opacity-50';
  return <section className="rounded-2xl border border-slate-700 bg-slate-900 overflow-hidden">
    <button type="button" aria-expanded={open} className="flex w-full items-center gap-4 p-5 text-left hover:bg-slate-800/70"
      onClick={() => { if (!open) void run(); setOpen(!open); }}>
      <span className="rounded-xl bg-teal-400/10 p-3 text-teal-300"><Building2 size={21}/></span>
      <span className="flex-1"><strong className="block text-white">{ka ? 'კომპანიების სია' : 'Employer watchlist'}</strong>
      <span className="text-xs text-slate-400">Greenhouse · Lever · Ashby</span></span>
      <ChevronDown className={open ? 'rotate-180 text-teal-300' : 'text-slate-400'}/>
    </button>
    {open && <div className="px-5 pb-5 space-y-4 text-sm text-slate-300">
      <p>{ka ? 'საჯარო ვაკანსიები მოწმდება ყოველ 6 საათში. ჩასვით ბმული ან CSV სია.' :
        'Check public boards every 6 hours. Paste a careers URL, board slug or CSV rows.'}</p>
      <fieldset disabled={busy} className="flex flex-col sm:flex-row gap-2">
        <select aria-label={ka ? 'პორტალი' : 'Portal'} className={btn} value={source} onChange={e => setSource(e.target.value)}>
          <option value="greenhouse">Greenhouse</option><option value="lever">Lever</option><option value="ashby">Ashby</option>
        </select>
        <textarea rows={1} aria-label={ka ? 'კომპანიის ბმული' : 'Board URL or CSV'} className="rounded-lg bg-slate-950 border border-slate-700 flex-1 min-w-0 p-3"
          placeholder="https://jobs.lever.co/company  ·  provider,slug,label" value={input} onChange={e => setInput(e.target.value)}/>
        <button className="rounded-lg px-4 py-3 text-sm font-semibold bg-teal-300 text-slate-950 disabled:opacity-50"
          disabled={!preview.length || preview.length > 50} onClick={() => void run('', 'POST', preview)}>
          {ka ? 'დამატება' : 'Add boards'} {preview.length || ''}</button>
        <button className={btn} aria-label={ka ? 'განახლება' : 'Reload boards'} onClick={() => void run()}><RefreshCw size={16}/></button>
      </fieldset>
      {preview.length > 0 && <div className="max-h-32 overflow-auto text-xs break-all text-teal-200">
        {preview.map((p,i) => <div key={i}>{p.slug.includes('://') ? p.slug : p.provider + ' / ' + p.slug} {p.label}</div>)}
        {preview.length > 50 && (ka ? 'მაქსიმუმ 50' : 'Maximum 50 rows')}</div>}
      <div role="status" className="text-xs text-teal-200">{busy ? (ka ? 'იტვირთება…' : 'Updating…') : message ||
        (boards.length ? '' : ka ? 'სია ცარიელია' : 'No boards yet')}</div>
      {boards.map(b => <div key={b.id} className="border-t border-slate-800 pt-4 flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 break-words"><a href={b.source_url} target="_blank" rel="noopener noreferrer" className="text-white underline">{b.label}</a> · {b.provider} / {b.slug}
          <div className="text-xs text-slate-400 mt-1">{ka ? 'შემოწმება' : 'Checked'} {date(b.last_checked)} · {ka ? 'წარმატებული' : 'Last success'} {date(b.last_success)}</div>
          <p className="text-xs">{b.stale && (ka ? 'მონაცემები მოძველებულია · ' : 'Stale results · ')}
            {!b.paused && (ka ? 'შემდეგი შემოწმება' : 'Next check')} {!b.paused && date(b.next_scan)}</p></div>
        <span className="text-teal-200 text-xs">{b.busy ? '…' : b.status.replace(/_/g,' ')} · {ka ? 'ჩამოტვირთული' : 'Fetched'} {b.found} · {ka ? 'ფილტრი გაიარა' : 'Passed filters'} {b.matched}</span>
        <fieldset disabled={busy} className="flex flex-wrap gap-2">
          <select className={btn} aria-label={ka ? 'დამსაქმებლის ტიპი' : 'Employer type'}
            value={b.agency == null ? '' : String(b.agency)}
            onChange={e => void run('/'+b.id, 'PATCH', {agency: e.target.value === 'true'})}>
            <option value="" disabled>{ka ? 'უცნობია' : 'Unspecified'}</option>
            <option value="false">{ka ? 'დამსაქმებელი' : 'Direct employer'}</option>
            <option value="true">{ka ? 'სააგენტო' : 'Agency'}</option>
          </select>
          <button className={btn} disabled={b.paused || b.busy || b.retry_at * 1000 > Date.now()} onClick={() => void run('/'+b.id+'/refresh','POST')}>{ka ? 'შემოწმება' : 'Check now'}</button>
          <button className={btn} onClick={() => void run('/'+b.id,'PATCH',{paused: !b.paused})}>{b.paused ? (ka ? 'გაგრძელება' : 'Resume') : (ka ? 'პაუზა' : 'Pause')}</button>
          <button className={btn} aria-label={(ka ? 'წაშლა ' : 'Remove ')+b.label} onClick={() => {
            if (confirm((ka ? 'წავშალოთ ' : 'Remove ')+b.label+'?')) void run('/'+b.id,'DELETE');
          }}><Trash2 size={15}/></button>
        </fieldset>
      </div>)}
    </div>}
  </section>;
}
