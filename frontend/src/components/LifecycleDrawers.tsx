import React, { useEffect, useState } from 'react';
import {
  X,
  ClipboardCheck,
  Sparkles,
  CalendarPlus,
  Send,
  Users,
  Plus,
  Trash2,
  ExternalLink,
  Copy,
  Check,
  Scale,
  AlertTriangle,
  Award,
  GraduationCap,
} from 'lucide-react';
import {
  ApplicationItem,
  AssessmentTaskItem,
  NetworkingContactItem,
  OfferCompareItemInput,
  OfferCompareResponse,
} from '../types';
import {
  addSkillToActionPlan,
  compareOffers,
  createAssessmentTask,
  createNetworkingContact,
  createOfferCounterDraft,
  createRejectionFeedbackDraft,
  deleteNetworkingContact,
  fetchApplicationAssessments,
  fetchNetworkingContacts,
  generateContactOutreach,
  reviewAssessmentDraft,
  syncAssessmentCalendar,
  updateApplication,
  updateAssessmentTask,
} from '../services/api';
import { useLanguage } from '../contexts/LanguageContext';

export const AssessmentWorkspaceModal: React.FC<{
  app: ApplicationItem | null;
  onClose: () => void;
}> = ({ app, onClose }) => {
  const { lang } = useLanguage();
  const [tasks, setTasks] = useState<AssessmentTaskItem[]>([]);
  const [activeTask, setActiveTask] = useState<AssessmentTaskItem | null>(null);
  const [title, setTitle] = useState('');
  const [briefText, setBriefText] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [draftNotes, setDraftNotes] = useState('');
  const [reviewFeedback, setReviewFeedback] = useState<{
    readiness_score: number;
    strengths: string[];
    gaps: string[];
    improvements: string[];
  } | null>(null);
  const [calMsg, setCalMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  useEffect(() => {
    if (!app) return;
    fetchApplicationAssessments(app.id)
      .then((list) => {
        const arr = Array.isArray(list) ? list : [];
        setTasks(arr);
        if (arr[0]) {
          setActiveTask(arr[0]);
          setDraftNotes(arr[0].submission_notes || '');
        }
      })
      .catch(() => setTasks([]));
  }, [app]);

  if (!app) return null;

  const handleCreate = async () => {
    if (!title.trim() || !briefText.trim()) return;
    setBusy(true);
    setErr('');
    try {
      const created = await createAssessmentTask(app.id, {
        title: title.trim(),
        brief_text: briefText.trim(),
        deadline_at: dueDate || undefined,
        language: lang,
      });
      setTasks((prev) => [created, ...prev]);
      setActiveTask(created);
      setDraftNotes(created.submission_notes || '');
      setTitle('');
      setBriefText('');
    } catch (e: any) {
      setErr(e?.message || 'Failed to create assessment');
    } finally {
      setBusy(false);
    }
  };

  const handleReviewDraft = async () => {
    if (!activeTask || !draftNotes.trim()) return;
    setBusy(true);
    setErr('');
    try {
      const res = await reviewAssessmentDraft(app.id, activeTask.id, draftNotes.trim(), lang);
      setReviewFeedback(res);
    } catch (e: any) {
      setErr(e?.message || 'Failed to review draft');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveStatus = async (status: string) => {
    if (!activeTask) return;
    setBusy(true);
    try {
      const updated = await updateAssessmentTask(app.id, activeTask.id, {
        status,
        submission_notes: draftNotes,
      });
      setActiveTask(updated);
      setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    } finally {
      setBusy(false);
    }
  };

  const handleSyncCalendar = async () => {
    if (!activeTask) return;
    setBusy(true);
    setCalMsg('');
    try {
      const res = await syncAssessmentCalendar(app.id, activeTask.id);
      setCalMsg(res.message || 'Synced assessment deadline to calendar.');
    } catch (e: any) {
      setErr(e?.message || 'Calendar sync failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4 overflow-y-auto">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden">
        <div className="p-4 border-b border-slate-800 flex items-center justify-between bg-slate-950">
          <div className="flex items-center gap-2.5">
            <ClipboardCheck className="w-5 h-5 text-cyan-400" />
            <div>
              <h3 className="text-sm font-bold text-white">
                Take-Home Assessment &amp; Case Copilot — {app.company}
              </h3>
              <p className="text-[11px] text-slate-400">{app.role}</p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
          {err && <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-800 text-rose-300">{err}</div>}
          {calMsg && <div className="p-3 rounded-xl bg-emerald-950/50 border border-emerald-800 text-emerald-300">{calMsg}</div>}

          <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
            <div className="font-bold text-cyan-300 uppercase text-[11px]">Add New Take-Home / Case Study Prompt</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Assessment title (e.g. SQL + Product Case Study)"
                className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
              />
              <input
                type="datetime-local"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
                className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
              />
            </div>
            <textarea
              rows={3}
              value={briefText}
              onChange={(e) => setBriefText(e.target.value)}
              placeholder="Paste the full take-home task instructions, dataset description, or case prompt..."
              className="w-full bg-slate-900 border border-slate-700 rounded-lg p-3 text-white"
            />
            <div className="flex justify-end">
              <button
                type="button"
                disabled={busy || !title.trim() || !briefText.trim()}
                onClick={handleCreate}
                className="px-4 py-2 rounded-lg bg-cyan-700 hover:bg-cyan-600 text-white font-semibold disabled:opacity-50 flex items-center gap-1.5"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>{busy ? 'Generating Breakdown...' : 'Generate AI Breakdown'}</span>
              </button>
            </div>
          </div>

          {tasks.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {tasks.map((task) => (
                <button
                  key={task.id}
                  type="button"
                  onClick={() => {
                    setActiveTask(task);
                    setDraftNotes(task.submission_notes || '');
                    setReviewFeedback(null);
                  }}
                  className={`px-3 py-1.5 rounded-lg border text-xs font-semibold ${
                    activeTask?.id === task.id
                      ? 'bg-cyan-950 border-cyan-600 text-cyan-200'
                      : 'bg-slate-950 border-slate-800 text-slate-300'
                  }`}
                >
                  {task.title} ({task.status})
                </button>
              ))}
            </div>
          )}

          {activeTask && (
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-slate-950 border border-emerald-800/50 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-emerald-400 uppercase text-[11px]">AI Task Checklist &amp; Evaluation Rubric</span>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleSyncCalendar}
                    className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-800 hover:bg-emerald-700 text-white text-[11px] font-semibold"
                  >
                    <CalendarPlus className="w-3.5 h-3.5" /> Sync Deadline to Calendar
                  </button>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {activeTask.checklist_json && activeTask.checklist_json.length > 0 && (
                    <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                      <div className="font-bold text-cyan-300 mb-1">Checklist</div>
                      <ul className="list-disc pl-4 space-y-1 text-slate-300">
                        {activeTask.checklist_json.map((r, i) => (
                          <li key={i}>{typeof r === 'string' ? r : r.item}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {activeTask.edge_cases_json && activeTask.edge_cases_json.length > 0 && (
                    <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                      <div className="font-bold text-amber-300 mb-1">Edge Cases &amp; Risks</div>
                      <ul className="list-disc pl-4 space-y-1 text-slate-300">
                        {activeTask.edge_cases_json.map((r, i) => <li key={i}>{r}</li>)}
                      </ul>
                    </div>
                  )}
                </div>
              </div>

              <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
                <div className="font-bold text-indigo-300 uppercase text-[11px]">Draft Submission &amp; AI Pre-Submit Review</div>
                <textarea
                  rows={5}
                  value={draftNotes}
                  onChange={(e) => setDraftNotes(e.target.value)}
                  placeholder="Paste your draft solution, executive summary, SQL queries, or case notes for AI rubric review..."
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg p-3 text-white"
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => handleSaveStatus('IN_PROGRESS')}
                      className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-200 hover:bg-slate-700"
                    >
                      Save In Progress
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSaveStatus('SUBMITTED')}
                      className="px-3 py-1.5 rounded-lg bg-emerald-800 text-emerald-100 hover:bg-emerald-700"
                    >
                      Mark Submitted
                    </button>
                  </div>
                  <button
                    type="button"
                    disabled={busy || !draftNotes.trim()}
                    onClick={handleReviewDraft}
                    className="px-4 py-2 rounded-lg bg-indigo-700 hover:bg-indigo-600 text-white font-semibold disabled:opacity-50"
                  >
                    {busy ? 'Reviewing...' : 'AI Review My Draft'}
                  </button>
                </div>

                {reviewFeedback && (
                  <div className="p-3.5 rounded-xl bg-indigo-950/30 border border-indigo-800/60 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-indigo-200">AI Pre-Submission Review</span>
                      <span className="font-mono font-bold text-emerald-300">{reviewFeedback.readiness_score}/100</span>
                    </div>
                    {reviewFeedback.gaps?.length > 0 && (
                      <ul className="list-disc pl-4 text-amber-200 space-y-0.5">
                        {reviewFeedback.gaps.map((g, i) => <li key={i}>{g}</li>)}
                      </ul>
                    )}
                    {reviewFeedback.improvements?.length > 0 && (
                      <ul className="list-disc pl-4 text-slate-200 space-y-0.5">
                        {reviewFeedback.improvements.map((g, i) => <li key={i}>{g}</li>)}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export const RejectionPostMortemModal: React.FC<{
  app: ApplicationItem | null;
  onClose: () => void;
  onUpdated: () => void;
}> = ({ app, onClose, onUpdated }) => {
  const { lang } = useLanguage();
  const [stage, setStage] = useState(app?.rejection_stage || 'Technical / Role Interview');
  const [reason, setReason] = useState(app?.rejection_reason || '');
  const [gapSkill, setGapSkill] = useState('');
  const [draft, setDraft] = useState<{ subject: string; body_text: string; gmail_compose_url: string } | null>(null);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  if (!app) return null;

  const handleSaveAndDraft = async () => {
    setBusy(true);
    setNotice('');
    try {
      await updateApplication(app.id, { rejection_stage: stage, rejection_reason: reason } as any);
      const res = await createRejectionFeedbackDraft(app.id, {
        rejection_stage: stage,
        rejection_reason: reason,
        language: lang,
      });
      setDraft(res);
      onUpdated();
    } catch (e: any) {
      setNotice(e?.message || 'Could not generate feedback email');
    } finally {
      setBusy(false);
    }
  };

  const handlePushGap = async () => {
    if (!gapSkill.trim()) return;
    setBusy(true);
    try {
      await addSkillToActionPlan(gapSkill.trim(), app.role);
      setNotice(`Added "${gapSkill.trim()}" to your Skill Action Plans!`);
      setGapSkill('');
    } catch (e: any) {
      setNotice(e?.message || 'Failed to add skill to Action Plan');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-2xl w-full p-5 space-y-4 text-xs max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-5 h-5 text-amber-400" />
            <div>
              <h3 className="text-sm font-bold text-white">Rejection Post-Mortem — {app.company}</h3>
              <p className="text-[11px] text-slate-400">{app.role}</p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-white"><X className="w-5 h-5" /></button>
        </div>

        <div className="space-y-3">
          <label className="block">
            <span className="text-slate-300 font-semibold">Stage Where Rejection Happened</span>
            <select
              value={stage}
              onChange={(e) => setStage(e.target.value)}
              className="mt-1 w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
            >
              <option>CV / Resume Screen</option>
              <option>HR Screening</option>
              <option>Assessment / Case</option>
              <option>Technical / Role Interview</option>
              <option>Cultural Fit / Final Round</option>
            </select>
          </label>
          <label className="block">
            <span className="text-slate-300 font-semibold">Notes / Feedback Received</span>
            <textarea
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="What went well, what tripped you up, or what feedback did the recruiter share?"
              className="mt-1 w-full bg-slate-950 border border-slate-700 rounded-lg p-2.5 text-white"
            />
          </label>

          <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
            <div className="font-bold text-emerald-300 flex items-center gap-1.5">
              <GraduationCap className="w-4 h-4" /> Push Skill Gap to Action Plan
            </div>
            <div className="flex gap-2">
              <input
                value={gapSkill}
                onChange={(e) => setGapSkill(e.target.value)}
                placeholder="e.g. SQL Window Functions, IFRS, System Design..."
                className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-white"
              />
              <button
                type="button"
                disabled={busy || !gapSkill.trim()}
                onClick={handlePushGap}
                className="px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white font-semibold"
              >
                Add to Plan
              </button>
            </div>
          </div>

          <button
            type="button"
            disabled={busy}
            onClick={handleSaveAndDraft}
            className="w-full py-2.5 rounded-xl bg-indigo-700 hover:bg-indigo-600 text-white font-semibold flex items-center justify-center gap-2"
          >
            <Send className="w-4 h-4" /> Save Post-Mortem &amp; Draft Polite Feedback Email ({lang.toUpperCase()})
          </button>

          {notice && <div className="p-2.5 rounded-lg bg-emerald-950/60 border border-emerald-800 text-emerald-200">{notice}</div>}

          {draft && (
            <div className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
              <div className="font-bold text-white">Subject: {draft.subject}</div>
              <pre className="whitespace-pre-wrap font-sans text-slate-300 bg-slate-900 p-3 rounded-lg">{draft.body_text}</pre>
              <a
                href={draft.gmail_compose_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-700 text-white font-semibold"
              >
                Open in Gmail Compose <ExternalLink className="w-3.5 h-3.5" />
              </a>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export const OfferNegotiationModal: React.FC<{
  app: ApplicationItem | null;
  compareOnly?: boolean;
  onClose: () => void;
}> = ({ app, compareOnly = false, onClose }) => {
  const { lang } = useLanguage();
  const [tab, setTab] = useState<'counter' | 'compare'>(compareOnly ? 'compare' : 'counter');
  const [offeredSalary, setOfferedSalary] = useState(app?.salary_estimate || '4500');
  const [targetSalary, setTargetSalary] = useState('5200');
  const [currency, setCurrency] = useState<'GEL' | 'USD' | 'EUR'>('GEL');
  const [leverage, setLeverage] = useState('');
  const [counterDraft, setCounterDraft] = useState<{ subject: string; body_text: string; gmail_compose_url: string } | null>(null);
  const [offers, setOffers] = useState<OfferCompareItemInput[]>([
    {
      label: app?.company || 'Local Labor Offer',
      company: app?.company || 'Georgian Employer',
      monthly_gross: 5500,
      currency: 'GEL',
      contract_type: 'LOCAL_EMPLOYMENT',
      annual_bonus_original: 2000,
      health_insurance_gel_monthly: 200,
      remote_mode: 'HYBRID',
    },
    {
      label: 'Remote B2B 1% IE',
      company: 'Global Remote Co',
      monthly_gross: 2400,
      currency: 'USD',
      contract_type: 'REMOTE_B2B_IE',
      annual_bonus_original: 0,
      health_insurance_gel_monthly: 0,
      remote_mode: 'REMOTE',
    },
  ]);
  const [cmpResult, setCmpResult] = useState<OfferCompareResponse | null>(null);
  const [busy, setBusy] = useState(false);

  if (!app && !compareOnly) return null;

  const handleGenerateCounter = async () => {
    if (!app) return;
    setBusy(true);
    try {
      const res = await createOfferCounterDraft(app.id, {
        offered_salary: offeredSalary,
        target_salary: targetSalary,
        currency,
        language: lang,
        key_leverage: leverage,
      });
      setCounterDraft(res);
    } finally {
      setBusy(false);
    }
  };

  const handleCompare = async () => {
    setBusy(true);
    try {
      setCmpResult(await compareOffers(offers));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4 overflow-y-auto">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-3xl w-full p-5 space-y-4 text-xs max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <Award className="w-5 h-5 text-emerald-400" />
            <h3 className="text-sm font-bold text-white">
              {compareOnly ? 'Offer Comparator (Georgia 20%+2% vs 1% IE B2B)' : `Offer & Negotiation — ${app?.company}`}
            </h3>
          </div>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-white"><X className="w-5 h-5" /></button>
        </div>

        {!compareOnly && (
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setTab('counter')}
              className={`px-3 py-1.5 rounded-lg font-semibold ${tab === 'counter' ? 'bg-emerald-700 text-white' : 'bg-slate-800 text-slate-300'}`}
            >
              Counter-Offer Email
            </button>
            <button
              type="button"
              onClick={() => setTab('compare')}
              className={`px-3 py-1.5 rounded-lg font-semibold flex items-center gap-1.5 ${tab === 'compare' ? 'bg-emerald-700 text-white' : 'bg-slate-800 text-slate-300'}`}
            >
              <Scale className="w-3.5 h-3.5" /> Side-by-Side Offer Comparator
            </button>
          </div>
        )}

        {tab === 'counter' && app && (
          <div className="space-y-3">
            <div className="grid grid-cols-3 gap-2">
              <input value={offeredSalary} onChange={(e) => setOfferedSalary(e.target.value)} placeholder="Offered" className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white" />
              <input value={targetSalary} onChange={(e) => setTargetSalary(e.target.value)} placeholder="Target" className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white" />
              <select value={currency} onChange={(e) => setCurrency(e.target.value as any)} className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white">
                <option value="GEL">GEL</option>
                <option value="USD">USD</option>
                <option value="EUR">EUR</option>
              </select>
            </div>
            <input
              value={leverage}
              onChange={(e) => setLeverage(e.target.value)}
              placeholder="Optional leverage (e.g. competing offer, direct domain results, certifications)"
              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
            />
            <button
              type="button"
              disabled={busy}
              onClick={handleGenerateCounter}
              className="px-4 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-600 text-white font-semibold"
            >
              {busy ? 'Generating...' : `Generate Counter-Offer Draft (${lang.toUpperCase()})`}
            </button>
            {counterDraft && (
              <div className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
                <div className="font-bold text-white">{counterDraft.subject}</div>
                <pre className="whitespace-pre-wrap font-sans text-slate-300 bg-slate-900 p-3 rounded-lg">{counterDraft.body_text}</pre>
                <a
                  href={counterDraft.gmail_compose_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-700 text-white font-semibold"
                >
                  Open in Gmail <ExternalLink className="w-3.5 h-3.5" />
                </a>
              </div>
            )}
          </div>
        )}

        {tab === 'compare' && (
          <div className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {offers.map((o, idx) => (
                <div key={idx} className="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
                  <input
                    value={o.label}
                    onChange={(e) => setOffers((prev) => prev.map((it, i) => (i === idx ? { ...it, label: e.target.value, company: e.target.value } : it)))}
                    className="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white font-semibold"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      type="number"
                      value={o.monthly_gross}
                      onChange={(e) => setOffers((prev) => prev.map((it, i) => (i === idx ? { ...it, monthly_gross: Number(e.target.value) } : it)))}
                      className="bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white"
                    />
                    <select
                      value={o.currency}
                      onChange={(e) => setOffers((prev) => prev.map((it, i) => (i === idx ? { ...it, currency: e.target.value as any } : it)))}
                      className="bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white"
                    >
                      <option value="GEL">GEL</option>
                      <option value="USD">USD</option>
                      <option value="EUR">EUR</option>
                    </select>
                  </div>
                  <select
                    value={o.contract_type}
                    onChange={(e) => setOffers((prev) => prev.map((it, i) => (i === idx ? { ...it, contract_type: e.target.value as any } : it)))}
                    className="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white"
                  >
                    <option value="LOCAL_EMPLOYMENT">Georgia Local Labor (20% PIT + 2% Pension)</option>
                    <option value="REMOTE_B2B_IE">Georgia Individual Entrepreneur (1% Small Business)</option>
                  </select>
                </div>
              ))}
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={handleCompare}
              className="px-4 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-600 text-white font-semibold"
            >
              {busy ? 'Calculating...' : 'Compare Net Take-Home (GEL)'}
            </button>
            {cmpResult && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {cmpResult.offers.map((c, idx) => {
                  const isWin = cmpResult.recommended_label === c.label;
                  return (
                    <div
                      key={idx}
                      className={`p-3.5 rounded-xl border space-y-1 ${
                        isWin ? 'bg-emerald-950/40 border-emerald-600' : 'bg-slate-950 border-slate-800'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-white">{c.label}</span>
                        {isWin && <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-600 text-white">HIGHEST NET</span>}
                      </div>
                      <div className="text-lg font-extrabold text-emerald-300">
                        {c.monthly_net_gel.toLocaleString()} GEL / mo net
                      </div>
                      <div className="text-slate-400">
                        Annual Value: <strong className="text-slate-200">{c.total_annual_value_gel.toLocaleString()} GEL</strong> (Tax: {c.effective_tax_rate_pct}%)
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export const ContactsCrmPanel: React.FC<{ applications: ApplicationItem[] }> = ({ applications }) => {
  const { lang } = useLanguage();
  const [contacts, setContacts] = useState<NetworkingContactItem[]>([]);
  const [company, setCompany] = useState('');
  const [name, setName] = useState('');
  const [roleTitle, setRoleTitle] = useState('Talent Acquisition / Hiring Manager');
  const [linkedinUrl, setLinkedinUrl] = useState('');
  const [email, setEmail] = useState('');
  const [contactType, setContactType] = useState<'RECRUITER' | 'HIRING_MANAGER' | 'REFERRAL' | 'ALUMNI'>('RECRUITER');
  const [outreachText, setOutreachText] = useState('');
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetchNetworkingContacts().then((r) => setContacts(Array.isArray(r) ? r : [])).catch(() => setContacts([]));
  }, []);

  const handleAdd = async () => {
    if (!company.trim() || !name.trim()) return;
    setBusy(true);
    try {
      const created = await createNetworkingContact({
        company: company.trim(),
        name: name.trim(),
        role_title: roleTitle.trim(),
        linkedin_url: linkedinUrl.trim() || undefined,
        email: email.trim() || undefined,
        contact_type: contactType,
      });
      setContacts((prev) => [created, ...prev]);
      setCompany('');
      setName('');
      setLinkedinUrl('');
      setEmail('');
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateOutreach = async (c: NetworkingContactItem) => {
    setBusy(true);
    try {
      const res = await generateContactOutreach({
        contact_name: c.name,
        contact_role: c.role_title,
        company: c.company,
        message_type: 'linkedin_connection_note',
        language: lang,
      });
      setOutreachText(`${res.subject}\n\n${res.body}`);
    } finally {
      setBusy(false);
    }
  };

  const uniqueCompanies = Array.from(new Set(applications.map((a) => a.company).filter(Boolean))).slice(0, 8);

  return (
    <div className="space-y-4 text-xs">
      {uniqueCompanies.length > 0 && (
        <div className="p-4 rounded-2xl bg-slate-900 border border-slate-800 space-y-2">
          <div className="font-bold text-cyan-300 uppercase text-[11px] flex items-center gap-1.5">
            <Users className="w-4 h-4" /> 1-Click LinkedIn Hiring Manager &amp; Alumni Finder
          </div>
          <div className="flex flex-wrap gap-2">
            {uniqueCompanies.map((comp) => (
              <div key={comp} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800">
                <span className="font-semibold text-white">{comp}</span>
                <a
                  href={`https://www.linkedin.com/search/results/people/?keywords=${encodeURIComponent(`${comp} recruiter OR hiring manager`)}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-cyan-400 hover:underline flex items-center gap-0.5"
                >
                  Recruiters <ExternalLink className="w-3 h-3" />
                </a>
                <span className="text-slate-600">|</span>
                <a
                  href={`https://www.linkedin.com/search/results/people/?keywords=${encodeURIComponent(`${comp} TSU OR Free University OR Ilia State`)}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-emerald-400 hover:underline flex items-center gap-0.5"
                >
                  Alumni <ExternalLink className="w-3 h-3" />
                </a>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="p-4 rounded-2xl bg-slate-900 border border-slate-800 space-y-3">
        <div className="font-bold text-white flex items-center gap-1.5">
          <Plus className="w-4 h-4 text-emerald-400" /> Add Recruiter, Hiring Manager, or Referral Contact
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <input value={company} onChange={(e) => setCompany(e.target.value)} placeholder="Company *" className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white" />
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Contact Full Name *" className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white" />
          <input value={roleTitle} onChange={(e) => setRoleTitle(e.target.value)} placeholder="Role Title" className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white" />
          <input value={linkedinUrl} onChange={(e) => setLinkedinUrl(e.target.value)} placeholder="LinkedIn Profile URL" className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white" />
          <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email (optional)" className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white" />
          <select value={contactType} onChange={(e) => setContactType(e.target.value as any)} className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white">
            <option value="RECRUITER">Recruiter</option>
            <option value="HIRING_MANAGER">Hiring Manager</option>
            <option value="REFERRAL">Employee Referral</option>
            <option value="ALUMNI">University Alumni</option>
          </select>
        </div>
        <button
          type="button"
          disabled={busy || !company.trim() || !name.trim()}
          onClick={handleAdd}
          className="px-4 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white font-semibold disabled:opacity-50"
        >
          Save Contact
        </button>
      </div>

      {outreachText && (
        <div className="p-4 rounded-2xl bg-indigo-950/40 border border-indigo-800 space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-bold text-indigo-200">AI Personalized Outreach ({lang.toUpperCase()})</span>
            <button
              type="button"
              onClick={() => {
                navigator.clipboard.writeText(outreachText);
                setCopied(true);
                setTimeout(() => setCopied(false), 2000);
              }}
              className="flex items-center gap-1 px-2.5 py-1 rounded bg-indigo-700 text-white font-semibold"
            >
              {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
          <pre className="whitespace-pre-wrap font-sans text-slate-200 bg-slate-950 p-3 rounded-xl">{outreachText}</pre>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
        {contacts.map((c) => (
          <div key={c.id} className="p-3.5 rounded-xl bg-slate-900 border border-slate-800 space-y-2">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="font-bold text-white">{c.name}</div>
                <div className="text-slate-400">{c.role_title} @ <span className="text-emerald-300">{c.company}</span></div>
              </div>
              <button
                type="button"
                onClick={async () => {
                  await deleteNetworkingContact(c.id);
                  setContacts((prev) => prev.filter((x) => x.id !== c.id));
                }}
                className="text-slate-500 hover:text-rose-400"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="button"
                disabled={busy}
                onClick={() => handleGenerateOutreach(c)}
                className="px-2.5 py-1 rounded-lg bg-indigo-700 hover:bg-indigo-600 text-white font-semibold flex items-center gap-1"
              >
                <Sparkles className="w-3 h-3" /> Draft Outreach
              </button>
              {c.linkedin_url && (
                <a href={c.linkedin_url} target="_blank" rel="noopener noreferrer" className="text-cyan-400 hover:underline flex items-center gap-1">
                  LinkedIn <ExternalLink className="w-3 h-3" />
                </a>
              )}
            </div>
          </div>
        ))}
        {contacts.length === 0 && (
          <div className="col-span-full p-8 text-center text-slate-400 rounded-xl bg-slate-900/50 border border-slate-800">
            No recruiter or referral contacts saved yet. Add your first contact above to generate personalized outreach.
          </div>
        )}
      </div>
    </div>
  );
};
