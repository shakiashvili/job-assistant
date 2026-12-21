import { useState } from 'react';
import type { DbJobPosting } from '../types';
import { apiJson } from '../services/api';

const labels: Record<string, [string, string]> = {
  REGION_RESTRICTED: ['Residency restricted', 'საცხოვრებელი ქვეყნის შეზღუდვა'],
  GEORGIA_UNCONFIRMED: ['Georgia eligibility unconfirmed', 'საქართველოდან მუშაობა დაუდასტურებელია'],
  OFFICE_ONBOARDING: ['Office onboarding required', 'საჭიროა ოფისში მისვლა'],
  WORKPLACE_UNKNOWN: ['Work mode unknown', 'სამუშაო რეჟიმი უცნობია'],
  WORKPLACE_CONFLICT: ['Conflicting workplace terms', 'სამუშაო რეჟიმის წინააღმდეგობა'],
  WORKPLACE_ONSITE: ['Onsite', 'ოფისში'],
  WORKPLACE_HYBRID: ['Hybrid', 'ჰიბრიდული'],
  EMPLOYEE_ONLY: ['Employees only', 'მხოლოდ თანამშრომლები'],
  CONTRACT_UNCONFIRMED: ['Contractor terms missing', 'კონტრაქტის პირობები უცნობია'],
};

export function EligibilityReview({ job, ka }: { job: DbJobPosting; ka: boolean }) {
  const [text, setText] = useState('');
  const [preview, setPreview] = useState<Partial<DbJobPosting>>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  function summary(item: Partial<DbJobPosting>) {
    const reasons = (item.reason_codes ?? []).map(code => labels[code]?.[ka ? 1 : 0] ?? code);
    if (item.b2b_ready) reasons.unshift(ka ? 'დისტანციური კონტრაქტორი' : 'Remote contractor');
    if (item.georgia_eligible) reasons.push(ka ? 'შესაძლებელია საქართველოდან' : 'Georgia eligible');
    if (item.experience_conflict) reasons.push((ka ? 'გამოცდილების შეუსაბამობა ' : 'Title conflicts with ') + item.experience_evidence);
    return reasons.join(' · ');
  }
  async function check() {
    setBusy(true);
    setError(false);
    try {
      setPreview(await apiJson<Partial<DbJobPosting>>('/jobs/review-description', {
        method: 'POST',
        body: { title: job.title, description: text },
      }));
    } catch { setError(true); }
    finally { setBusy(false); }
  }
  return <details className="my-2 min-w-0 break-words text-xs text-slate-300" onClick={event => event.stopPropagation()} onKeyDown={event => event.stopPropagation()}>
    <summary className="cursor-pointer text-teal-200 focus-visible:outline">{summary(job)} · {ka ? 'მტკიცებულება' : 'Evidence'}</summary>
    {job.possible_duplicate && <p>{ka ? 'შესაძლო დუბლიკატი' : 'Possible duplicate'}</p>}
    <p>{[job.remote_type, job.engagement, job.working_hours, job.source_evidence?.location, job.source_evidence?.captured_at].filter(Boolean).join(' · ')}</p>
    {job.evidence?.map((line, index) => <blockquote key={index} className="my-2 border-l pl-2">{line}</blockquote>)}
    {job.source_urls?.filter(url => url !== job.url && /^https?:\/\//i.test(url)).map(url =>
      <a key={url} href={url} target="_blank" rel="noopener noreferrer" className="block underline">{url}</a>)}
    <label className="block mt-2">{ka ? 'ჩასვით აღწერა შესადარებლად' : 'Paste description to compare'}
      <textarea className="block w-full bg-slate-950 p-2" maxLength={50000} value={text} disabled={busy}
        onChange={e => { setText(e.target.value); setPreview(undefined); }} />
    </label>
    <button type="button" className="rounded border p-2" disabled={busy || !text.trim()} onClick={check}>
      {ka ? 'შედარება შენახვის გარეშე' : 'Compare without saving'}
    </button>
    <div role="status">
      {error && (ka ? 'შედარება ვერ მოხერხდა' : 'Comparison failed')}
      {preview && <p>{ka ? 'ჩასმული ტექსტი' : 'Pasted description'} · {summary(preview)}</p>}
    </div>
  </details>;
}
