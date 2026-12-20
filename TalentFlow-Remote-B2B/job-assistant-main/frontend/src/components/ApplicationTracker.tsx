import React, { useState, useEffect } from 'react';
import {
  LayoutDashboard,
  Plus,
  ExternalLink,
  Trash2,
  Calendar,
  CalendarPlus,
  Building2,
  Download,
  ChevronRight,
  ChevronLeft,
  X,
  Clock,
  DollarSign,
  Sparkles,
  Mail,
  GripVertical,
  CheckCircle2,
  RefreshCw,
  RotateCcw,
  Send,
  ClipboardCheck,
  Users,
  Scale,
  AlertTriangle,
  Award,
} from 'lucide-react';
import {
  fetchApplications,
  createApplication,
  updateApplication,
  deleteApplication,
  downloadApplicationsExport,
  fetchGoogleCalendarStatus,
  fetchGoogleOAuthConsentUrl,
  createApplicationCalendarEvent,
  downloadApplicationCalendarIcs,
  syncGmailStatusSuggestions,
  applyStatusSuggestion,
  createFollowUpDraft,
  downloadAuthorizedFile,
  generateCvEdition,
  prepareInterviewFromJd,
  fetchSavedJobs,
  unsaveJob,
} from '../services/api';
import { ApplicationItem, GoogleCalendarEventResponse, GoogleCalendarStatus } from '../types';
import { InterviewPrepModal } from './InterviewPrepModal';
import { EmailDispatchModal } from './EmailDispatchModal';
import {
  AssessmentWorkspaceModal,
  ContactsCrmPanel,
  OfferNegotiationModal,
  RejectionPostMortemModal,
} from './LifecycleDrawers';
import { useLanguage } from '../contexts/LanguageContext';

export const KANBAN_STAGES = [
  'Discovered',
  'Applied',
  'HR Screening',
  'Assessment / Case',
  'Technical / Role Interview',
  'Cultural Fit / Final Round',
  'Offer',
  'Rejected',
] as const;

const INTERVIEW_STAGES: ReadonlySet<KanbanStage> = new Set([
  'HR Screening',
  'Assessment / Case',
  'Technical / Role Interview',
  'Cultural Fit / Final Round',
]);

const STAGE_TO_ROUND: Record<string, string> = {
  'HR Screening': 'HR_SCREEN',
  'Assessment / Case': 'ASSESSMENT_CASE',
  'Technical / Role Interview': 'TECH_INTERVIEW',
  'Cultural Fit / Final Round': 'FINAL_ROUND',
};

export type KanbanStage = typeof KANBAN_STAGES[number];

export const ApplicationTracker: React.FC = () => {
  const { lang, t } = useLanguage();
  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [savedJobs, setSavedJobs] = useState<Array<{ saved_id: number; notes: string; saved_at: string; job: { id: number; title: string; company: string; url: string; portal: string } }>>([]);
  const [savedJobsError, setSavedJobsError] = useState<string | null>(null);
  const [activeView, setActiveView] = useState<'board' | 'contacts'>('board');
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);

  // Modal states for Copilot, Assessments, Rejection, Offers, Email & Inline Delete Confirm
  const [prepModalApp, setPrepModalApp] = useState<ApplicationItem | null>(null);
  const [quickJdPrepOpen, setQuickJdPrepOpen] = useState(false);
  const [quickJdCompany, setQuickJdCompany] = useState('');
  const [quickJdRole, setQuickJdRole] = useState('');
  const [quickJdText, setQuickJdText] = useState('');
  const [quickJdRound, setQuickJdRound] = useState('HR_SCREEN');
  const [quickJdBusy, setQuickJdBusy] = useState(false);
  const [quickJdErr, setQuickJdErr] = useState<string | null>(null);
  const [assessmentApp, setAssessmentApp] = useState<ApplicationItem | null>(null);
  const [rejectionApp, setRejectionApp] = useState<ApplicationItem | null>(null);
  const [offerApp, setOfferApp] = useState<ApplicationItem | null>(null);
  const [compareOffersOpen, setCompareOffersOpen] = useState(false);
  const [emailModalApp, setEmailModalApp] = useState<ApplicationItem | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  // Interview Notes, Full Card Editor & Google Calendar Modal State
  const [editingApp, setEditingApp] = useState<ApplicationItem | null>(null);
  const [modalCompany, setModalCompany] = useState('');
  const [modalRole, setModalRole] = useState('');
  const [modalStatus, setModalStatus] = useState<KanbanStage>('Discovered');
  const [modalSalaryExpected, setModalSalaryExpected] = useState('');
  const [modalSalaryOffered, setModalSalaryOffered] = useState('');
  const [modalRecruiterName, setModalRecruiterName] = useState('');
  const [modalRecruiterEmail, setModalRecruiterEmail] = useState('');
  const [modalFollowUpDate, setModalFollowUpDate] = useState('');
  const [modalInterviewDate, setModalInterviewDate] = useState('');
  const [modalDurationMins, setModalDurationMins] = useState(45);
  const [modalNotes, setModalNotes] = useState('');
  const [modalSaveBusy, setModalSaveBusy] = useState(false);
  const [modalSaveErr, setModalSaveErr] = useState('');
  const [createErr, setCreateErr] = useState('');
  const [createBusy, setCreateBusy] = useState(false);
  const [createPrepBlock, setCreatePrepBlock] = useState(true);
  const [calendarPrompted, setCalendarPrompted] = useState(false);
  const [calendarStatus, setCalendarStatus] = useState<GoogleCalendarStatus | null>(null);
  const [calendarResult, setCalendarResult] = useState<GoogleCalendarEventResponse | null>(null);
  const [calendarBusy, setCalendarBusy] = useState(false);
  const [calendarErr, setCalendarErr] = useState('');

  // Drag-and-Drop State
  const [draggingAppId, setDraggingAppId] = useState<string | null>(null);
  const [dragOverStage, setDragOverStage] = useState<KanbanStage | null>(null);

  // Human-Approved Gmail Reply Sync & +5d Follow-Up Draft State
  const [syncBusy, setSyncBusy] = useState(false);
  const [syncNotice, setSyncNotice] = useState<string | null>(null);
  const [gmailSuggestions, setGmailSuggestions] = useState<
    Array<{
      application_id: string;
      company: string;
      role: string;
      current_status: string;
      suggested_status: string;
      confidence: number;
      matched_signal: string;
      email_subject: string;
      email_from: string;
      email_snippet: string;
      detected_interview_datetime?: string | null;
      detected_round_type?: string | null;
      detected_meeting_link?: string | null;
    }>
  >([]);
  const [undoMove, setUndoMove] = useState<{
    application_id: string;
    company: string;
    previous_status: string;
    new_status: string;
  } | null>(null);
  const [followUpBusyId, setFollowUpBusyId] = useState<string | null>(null);
  const [cvBusyId, setCvBusyId] = useState<string | null>(null);

  // New form state
  const [newCompany, setNewCompany] = useState('');
  const [newRole, setNewRole] = useState('');
  const [newUrl, setNewUrl] = useState('');
  const [newPortal, setNewPortal] = useState('Jobs.ge');
  const [newStatus, setNewStatus] = useState<KanbanStage>('Discovered');
  const [newScore, setNewScore] = useState<number>(85);
  const [newSalary, setNewSalary] = useState('');
  const [newNotes, setNewNotes] = useState('');

  useEffect(() => {
    loadApps();
    fetchGoogleCalendarStatus()
      .then((st) => setCalendarStatus(st))
      .catch(() => setCalendarStatus(null));
  }, []);

  const loadApps = async () => {
    const [appsResult, savedResult] = await Promise.allSettled([fetchApplications(), fetchSavedJobs()]);
    if (appsResult.status === 'fulfilled') setApplications(appsResult.value);
    else console.error(appsResult.reason);
    if (savedResult.status === 'fulfilled') {
      setSavedJobs(savedResult.value.items);
      setSavedJobsError(null);
    } else {
      setSavedJobsError(savedResult.reason instanceof Error ? savedResult.reason.message : 'Could not load saved jobs.');
    }
  };

  const handleUnsave = async (jobId: number) => {
    try {
      await unsaveJob(jobId);
      setSavedJobs((items) => items.filter((item) => item.job.id !== jobId));
      setSavedJobsError(null);
    } catch (err) {
      setSavedJobsError(err instanceof Error ? err.message : 'Could not update saved jobs. Please retry.');
    }
  };

  const handleDownloadOrGenerateTailoredCv = async (app: ApplicationItem) => {
    setCvBusyId(app.id);
    setSyncNotice(null);
    const safeSlug = `${app.company}_${app.role}`.replace(/[^A-Za-z0-9_-]+/g, '_').slice(0, 64) || 'Tailored_CV';
    const fallbackName = `${safeSlug}.pdf`;
    try {
      if (app.cv_pdf_url) {
        try {
          const fname = app.cv_pdf_url.split('/').pop() || fallbackName;
          await downloadAuthorizedFile(app.cv_pdf_url, fname);
          return;
        } catch {
          // Existing PDF missing/404 -> seamlessly generate and link a fresh tailored ATS PDF
        }
      }
      const generated = await generateCvEdition({
        edition: 'tailored',
        target_role: app.role,
        target_company: app.company,
        job_url: app.url || undefined,
        job_description: String(app.jd_snapshot?.description_raw || app.notes || ''),
        cv_language: lang,
        include_letters: false,
      });
      const updated = await updateApplication(app.id, {
        cv_pdf_url: generated.pdf_url,
        cv_version_id: generated.cv_version_id ?? undefined,
      }).catch(() => ({ ...app, cv_pdf_url: generated.pdf_url, cv_version_id: generated.cv_version_id ?? app.cv_version_id }));
      setApplications((prev) => prev.map((a) => (a.id === app.id ? updated : a)));
      await downloadAuthorizedFile(generated.pdf_url, generated.pdf_filename || fallbackName);
      setSyncNotice(
        lang === 'ka'
          ? `მორგებული ATS PDF CV მომზადდა და ჩამოიტვირთა (${app.company}).`
          : `Tailored ATS PDF CV generated and downloaded for ${app.company}.`
      );
    } catch (err: any) {
      setSyncNotice(
        err?.message ||
          (lang === 'ka'
            ? 'მორგებული PDF CV-ის ჩამოტვირთვა ვერ მოხერხდა.'
            : 'Could not download or generate tailored PDF CV.')
      );
    } finally {
      setCvBusyId(null);
    }
  };

  const normalizeStage = (status: string): KanbanStage => {
    if (status === 'Saved' || status === 'STAGED' || status === 'Discovered') return 'Discovered';
    if (status === 'Applied' || status === 'SUBMITTED') return 'Applied';
    if (status === 'HR Screening' || status === 'HR_SCREEN' || status === 'Interviewing' || status === 'INTERVIEW') return 'HR Screening';
    if (status === 'Assessment / Case' || status === 'Assessment' || status === 'ASSESSMENT' || status === 'ASSESSMENT_CASE') return 'Assessment / Case';
    if (status === 'Technical / Role Interview' || status === 'Technical Interview' || status === 'TECH_INTERVIEW') return 'Technical / Role Interview';
    if (status === 'Cultural Fit / Final Round' || status === 'FINAL_INTERVIEW' || status === 'FINAL_ROUND' || status === 'Final Interview') return 'Cultural Fit / Final Round';
    if (status === 'Rejected' || status === 'REJECTED') return 'Rejected';
    if (status === 'Offer' || status === 'OFFER' || status === 'Offer / Rejected') return 'Offer';
    return 'Discovered';
  };

  const getDefaultTomorrowDateTimeLocal = () => {
    const dt = new Date(Date.now() + 24 * 60 * 60 * 1000);
    dt.setHours(10, 0, 0, 0);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
  };

  const toDateTimeLocalValue = (raw?: string | null) => {
    if (!raw) return '';
    return raw.trim().replace(' ', 'T').slice(0, 16);
  };

  const openInterviewModal = (app: ApplicationItem, suggestedFromStageMove = false) => {
    setEditingApp(app);
    setModalCompany(app.company || '');
    setModalRole(app.role || '');
    setModalStatus(normalizeStage(app.status));
    setModalSalaryExpected(app.salary_expected || app.salary_estimate || '');
    setModalSalaryOffered(app.salary_offered || '');
    setModalRecruiterName(app.recruiter_name || '');
    setModalRecruiterEmail(app.recruiter_email || '');
    setModalFollowUpDate(app.follow_up_date || '');
    const formatted = toDateTimeLocalValue(app.interview_date) || (suggestedFromStageMove ? getDefaultTomorrowDateTimeLocal() : '');
    setModalInterviewDate(formatted);
    setModalNotes(app.notes || '');
    setModalSaveErr('');
    setCalendarPrompted(suggestedFromStageMove);
    setCalendarResult(null);
    setCalendarErr('');
  };

  const moveApplicationToStage = async (appId: string, targetStage: KanbanStage) => {
    const currentApp = applications.find((a) => a.id === appId);
    if (!currentApp) return;
    const prevStage = normalizeStage(currentApp.status);
    if (prevStage === targetStage) return;

    const prevSnapshot = [...applications];
    setApplications((prev) =>
      prev.map((a) => (a.id === appId ? { ...a, status: targetStage } : a))
    );

    try {
      const updated = await updateApplication(appId, { status: targetStage });
      setApplications((prev) => prev.map((a) => (a.id === appId ? updated : a)));
      setSyncNotice(
        lang === 'ka'
          ? `შენახულია: ${updated.company} → ${t(`stage.${targetStage}`, targetStage)}`
          : `Saved: ${updated.company} moved to ${targetStage}`
      );
      if (INTERVIEW_STAGES.has(targetStage) && !INTERVIEW_STAGES.has(prevStage)) {
        openInterviewModal(updated, true);
      }
    } catch (err: any) {
      console.error(err);
      setApplications(prevSnapshot);
      setSyncNotice(
        err?.message ||
          (lang === 'ka' ? 'ეტაპის შენახვა ვერ მოხერხდა — სცადეთ თავიდან.' : 'Failed to save stage change — reverted.')
      );
    }
  };

  const handleStageShift = async (appId: string, currentStage: KanbanStage, direction: 'forward' | 'backward') => {
    const idx = KANBAN_STAGES.indexOf(currentStage);
    const targetIdx = direction === 'forward' ? idx + 1 : idx - 1;
    if (targetIdx < 0 || targetIdx >= KANBAN_STAGES.length) return;
    await moveApplicationToStage(appId, KANBAN_STAGES[targetIdx]);
  };

  const handleDragStartCard = (e: React.DragEvent, appId: string) => {
    setDraggingAppId(appId);
    e.dataTransfer.setData('text/plain', appId);
    e.dataTransfer.effectAllowed = 'move';
  };

  const handleDragEndCard = () => {
    setDraggingAppId(null);
    setDragOverStage(null);
  };

  const handleColumnDragOver = (e: React.DragEvent, stage: KanbanStage) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    if (dragOverStage !== stage) {
      setDragOverStage(stage);
    }
  };

  const handleColumnDrop = async (e: React.DragEvent, targetStage: KanbanStage) => {
    e.preventDefault();
    const droppedId = e.dataTransfer.getData('text/plain') || draggingAppId;
    setDraggingAppId(null);
    setDragOverStage(null);
    if (droppedId) {
      await moveApplicationToStage(droppedId, targetStage);
    }
  };

  const handleDelete = async (appId: string) => {
    setConfirmDeleteId(null);
    try {
      await deleteApplication(appId);
      setApplications((prev) => prev.filter((a) => a.id !== appId));
      setSyncNotice(lang === 'ka' ? 'აპლიკაცია წაიშალა დაფაზე.' : 'Application removed from Kanban board.');
    } catch (err: any) {
      console.error(err);
      setSyncNotice(err?.message || (lang === 'ka' ? 'წაშლა ვერ მოხერხდა.' : 'Failed to delete application.'));
    }
  };

  const handleSaveInterviewModal = async () => {
    if (!editingApp) return;
    setModalSaveBusy(true);
    setModalSaveErr('');
    try {
      const updated = await updateApplication(editingApp.id, {
        company: modalCompany.trim() || editingApp.company,
        role: modalRole.trim() || editingApp.role,
        status: modalStatus,
        salary_expected: modalSalaryExpected.trim(),
        salary_offered: modalSalaryOffered.trim(),
        recruiter_name: modalRecruiterName.trim(),
        recruiter_email: modalRecruiterEmail.trim(),
        follow_up_date: modalFollowUpDate.trim(),
        interview_date: modalInterviewDate,
        notes: modalNotes,
      });
      setApplications((prev) => prev.map((a) => (a.id === editingApp.id ? updated : a)));
      setSyncNotice(
        lang === 'ka'
          ? `ცვლილებები შენახულია (${updated.company} — ${updated.role}).`
          : `Saved all changes for ${updated.company} — ${updated.role}.`
      );
      setEditingApp(null);
    } catch (err: any) {
      console.error(err);
      setModalSaveErr(err?.message || (lang === 'ka' ? 'მონაცემების შენახვა ვერ მოხერხდა.' : 'Failed to save card changes.'));
    } finally {
      setModalSaveBusy(false);
    }
  };

  const handleSyncToGoogleCalendar = async () => {
    if (!editingApp) return;
    setCalendarBusy(true);
    setCalendarErr('');
    try {
      const dtToUse = modalInterviewDate || getDefaultTomorrowDateTimeLocal();
      if (!modalInterviewDate) setModalInterviewDate(dtToUse);
      const updated = await updateApplication(editingApp.id, {
        interview_date: dtToUse,
        notes: modalNotes,
      });
      setApplications((prev) => prev.map((a) => (a.id === editingApp.id ? updated : a)));

      const resp = await createApplicationCalendarEvent(editingApp.id, {
        interview_date: dtToUse,
        duration_minutes: modalDurationMins,
        summary: `Interview (${editingApp.status}): ${editingApp.role} at ${editingApp.company}`,
        description: modalNotes || `Track stage: ${editingApp.status}\nRole: ${editingApp.role}\nCompany: ${editingApp.company}`,
        create_prep_reminder: createPrepBlock,
        invite_recruiter: false,
        time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Tbilisi',
      });
      setCalendarResult(resp);
    } catch (err: any) {
      setCalendarErr(err?.message || 'Could not schedule Google Calendar event.');
    } finally {
      setCalendarBusy(false);
    }
  };

  const handleConnectGoogleAccount = async () => {
    try {
      const res = await fetchGoogleOAuthConsentUrl();
      if (res?.authorization_url) {
        window.open(res.authorization_url, '_blank', 'noopener,noreferrer');
      }
    } catch (err: any) {
      setCalendarErr(err?.message || 'Failed to launch Google OAuth consent flow.');
    }
  };

  const handleSyncGmailReplies = async () => {
    setSyncBusy(true);
    setSyncNotice(null);
    try {
      const res = await syncGmailStatusSuggestions();
      setGmailSuggestions(res.suggestions || []);
      if (!res.gmail_connected) {
        setSyncNotice('Connect Gmail OAuth (or configure IMAP in backend/.env) to scan employer replies automatically.');
      } else if (!res.suggestions?.length) {
        setSyncNotice(`Scanned ${res.messages_scanned} recent inbox messages — no new stage moves detected.`);
      } else {
        setSyncNotice(`Found ${res.suggestions.length} suggested stage update(s) from ${res.messages_scanned} messages. Review & approve below.`);
      }
    } catch (err: any) {
      setSyncNotice(err?.message || 'Could not scan Gmail replies.');
    } finally {
      setSyncBusy(false);
    }
  };

  const handleApproveSuggestion = async (s: (typeof gmailSuggestions)[number]) => {
    try {
      const res = await applyStatusSuggestion(
        s.application_id,
        s.suggested_status,
        `Gmail reply (${s.matched_signal}): ${s.email_subject}`
      );
      setGmailSuggestions((prev) => prev.filter((item) => item.application_id !== s.application_id));
      setUndoMove({
        application_id: res.application_id,
        company: s.company,
        previous_status: res.previous_status,
        new_status: res.new_status,
      });
      await loadApps();
    } catch (err: any) {
      setSyncNotice(err?.message || 'Failed to apply suggested stage move.');
    }
  };

  const handleUndoStageMove = async () => {
    if (!undoMove) return;
    try {
      await applyStatusSuggestion(undoMove.application_id, undoMove.previous_status, 'Undo Gmail sync move');
      setUndoMove(null);
      await loadApps();
    } catch (err: any) {
      setSyncNotice(err?.message || 'Undo failed.');
    }
  };

  const handleDraftFollowUp = async (app: ApplicationItem) => {
    setFollowUpBusyId(app.id);
    try {
      const res = await createFollowUpDraft(app.id, { days_since_applied: 5, language: lang, save_to_gmail: true });
      if (res.gmail_compose_url) {
        window.open(res.gmail_compose_url, '_blank', 'noopener,noreferrer');
      }
      setSyncNotice(
        res.gmail_draft_saved
          ? `Saved +5d follow-up draft for ${app.company} directly to Gmail Drafts.`
          : `Opened pre-filled +5d follow-up email compose window for ${app.company}.`
      );
    } catch (err: any) {
      setSyncNotice(err?.message || 'Could not prepare follow-up email draft.');
    } finally {
      setFollowUpBusyId(null);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCompany.trim() || !newRole.trim()) return;
    setCreateBusy(true);
    setCreateErr('');
    try {
      const cleanSalary = newSalary.trim() || undefined;
      const created = await createApplication({
        company: newCompany.trim(),
        role: newRole.trim(),
        url: newUrl.trim() || 'https://jobs.ge',
        portal: newPortal,
        status: newStatus,
        match_score: newScore,
        salary_estimate: cleanSalary,
        salary_expected: cleanSalary,
        notes: newNotes.trim(),
        applied_date: newStatus === 'Applied' ? new Date().toISOString().split('T')[0] : null,
      });

      setApplications((prev) => [created, ...prev]);
      setIsAddModalOpen(false);
      setNewCompany('');
      setNewRole('');
      setNewUrl('');
      setNewSalary('');
      setNewNotes('');
      setSyncNotice(
        lang === 'ka'
          ? `აპლიკაცია დაემატა დაფაზე: ${created.company} — ${created.role}`
          : `Saved to Kanban board: ${created.company} — ${created.role}`
      );
    } catch (err: any) {
      console.error(err);
      setCreateErr(err?.message || (lang === 'ka' ? 'აპლიკაციის შენახვა ვერ მოხერხდა.' : 'Could not save application.'));
    } finally {
      setCreateBusy(false);
    }
  };

  const stageBadgeStyles: Record<KanbanStage, string> = {
    'Discovered': 'border-cyan-500/35 text-cyan-300 bg-cyan-950/30',
    'Applied': 'border-indigo-500/35 text-indigo-300 bg-indigo-950/30',
    'HR Screening': 'border-amber-500/35 text-amber-300 bg-amber-950/30',
    'Assessment / Case': 'border-sky-500/35 text-sky-300 bg-sky-950/30',
    'Technical / Role Interview': 'border-violet-500/35 text-violet-300 bg-violet-950/30',
    'Cultural Fit / Final Round': 'border-fuchsia-500/35 text-fuchsia-300 bg-fuchsia-950/30',
    'Offer': 'border-emerald-500/40 text-emerald-300 bg-emerald-950/35',
    'Rejected': 'border-rose-500/40 text-rose-300 bg-rose-950/35',
  };

  const staleApps = applications.filter((a) => {
    const st = normalizeStage(a.status);
    if (st !== 'Applied' && st !== 'HR Screening') return false;
    const refDate = a.updated_at || a.applied_date;
    if (!refDate) return false;
    const ms = Date.now() - new Date(refDate).getTime();
    return Number.isFinite(ms) && ms >= 5 * 24 * 60 * 60 * 1000;
  });

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-slate-900/90 border border-slate-800 p-6 rounded-2xl shadow-sm">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-lg sm:text-xl font-bold text-white flex items-center gap-2">
              <LayoutDashboard className="w-5 h-5 text-emerald-400" />
              {t('tracker.title')}
            </h2>
            <span className="hidden sm:inline-block text-[10px] uppercase font-bold px-2 py-0.5 rounded bg-emerald-950/70 text-emerald-300 border border-emerald-700/50">
              8-Stage Lifecycle + Calendar + CRM
            </span>
          </div>
          <div className="flex items-center gap-2 mt-2.5">
            <button
              type="button"
              onClick={() => setActiveView('board')}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 ${
                activeView === 'board' ? 'bg-emerald-700 text-white' : 'bg-slate-800 text-slate-300 hover:text-white'
              }`}
            >
              <LayoutDashboard className="w-3.5 h-3.5" /> {t('tracker.boardTab')}
            </button>
            <button
              type="button"
              onClick={() => setActiveView('contacts')}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 ${
                activeView === 'contacts' ? 'bg-emerald-700 text-white' : 'bg-slate-800 text-slate-300 hover:text-white'
              }`}
            >
              <Users className="w-3.5 h-3.5" /> {t('tracker.contactsTab')}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start sm:self-auto">
          <button
            type="button"
            onClick={() => {
              setQuickJdErr(null);
              setQuickJdPrepOpen(true);
            }}
            className="min-h-[44px] flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold text-indigo-200 bg-indigo-950/70 hover:bg-indigo-900/70 border border-indigo-700/60 transition-all"
          >
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            <span>{lang === 'ka' ? 'ინტერვიუს მომზადება (JD)' : 'Interview Prep (Paste JD)'}</span>
          </button>
          <button
            type="button"
            onClick={() => setCompareOffersOpen(true)}
            className="min-h-[44px] flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold text-emerald-200 bg-emerald-950/60 hover:bg-emerald-900/70 border border-emerald-700/50 transition-all"
          >
            <Scale className="w-3.5 h-3.5 text-emerald-400" />
            <span>{t('tracker.compareOffers')}</span>
          </button>
          <button
            type="button"
            onClick={handleSyncGmailReplies}
            disabled={syncBusy}
            className="min-h-[44px] flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold text-sky-200 bg-sky-950/60 hover:bg-sky-900/70 border border-sky-700/50 transition-all disabled:opacity-50"
            title="Scan Gmail inbox for employer replies and suggest stage moves (human-approved)"
          >
            <RefreshCw className={`w-3.5 h-3.5 text-sky-400 ${syncBusy ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>{syncBusy ? 'Scanning Gmail...' : t('tracker.gmailSync')}</span>
          </button>
          <button
            type="button"
            onClick={() => {
              downloadApplicationsExport('csv').catch(() => {});
            }}
            className="min-h-[44px] flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold text-slate-200 bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-all"
            title="Export application pipeline to CSV"
          >
            <Download className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
            <span>Export CSV</span>
          </button>
          <button
            onClick={() => setIsAddModalOpen(true)}
            className="min-h-[44px] flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-semibold text-white bg-gradient-to-r from-emerald-700 to-teal-700 hover:from-emerald-700 hover:to-teal-500 shadow-lg shadow-emerald-600/20 transition-all"
          >
            <Plus className="w-4 h-4" />
            <span>Add Application</span>
          </button>
        </div>
      </div>

      {activeView === 'board' && (
        <section aria-label={lang === 'ka' ? 'შენახული ვაკანსიები' : 'Saved jobs'} className="rounded-2xl border border-amber-800/50 bg-slate-900/70 p-4 space-y-3">
          <div className="flex items-center justify-between gap-3">
            <h3 className="font-semibold text-amber-200">{lang === 'ka' ? 'შენახული ვაკანსიები' : 'Saved opportunities'} ({savedJobs.length})</h3>
            {savedJobsError && <button type="button" onClick={() => void loadApps()} className="text-xs underline text-amber-200">{lang === 'ka' ? 'ხელახლა ცდა' : 'Retry'}</button>}
          </div>
          {savedJobsError ? (
            <p role="alert" className="text-sm text-rose-300">{savedJobsError}</p>
          ) : savedJobs.length ? (
            <ul className="space-y-2">
              {savedJobs.map(({ job }) => (
                <li key={job.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/60 px-3 py-2.5">
                  <div className="min-w-0">
                    <a href={job.url} target="_blank" rel="noopener noreferrer" className="font-medium text-white hover:text-emerald-300">{job.title}</a>
                    <p className="text-xs text-slate-400">{job.company} · {job.portal}</p>
                  </div>
                  <button type="button" onClick={() => void handleUnsave(job.id)} className="text-xs text-amber-200 hover:text-white">{lang === 'ka' ? 'ამოშლა' : 'Unsave'}</button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-500">{lang === 'ka' ? 'შენახული ვაკანსიები აქ გამოჩნდება.' : 'Saved jobs will appear here.'}</p>
          )}
        </section>
      )}

      {/* 5+ Day Stale-Application Follow-Up Reminder Banner */}
      {staleApps.length > 0 && activeView === 'board' && (
        <div className="p-4 rounded-2xl bg-amber-950/35 border border-amber-700/50 space-y-2.5 text-xs">
          <div className="font-bold text-amber-300 flex items-center gap-2">
            <Clock className="w-4 h-4" />
            <span>{t('tracker.staleBannerTitle')} ({staleApps.length})</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {staleApps.slice(0, 6).map((sa) => (
              <div key={sa.id} className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-slate-950/90 border border-amber-800/50">
                <span className="text-white font-semibold">{sa.company}</span>
                <span className="text-slate-400 truncate max-w-[160px]">{sa.role}</span>
                <button
                  type="button"
                  disabled={followUpBusyId === sa.id}
                  onClick={() => handleDraftFollowUp(sa)}
                  className="px-2.5 py-1 rounded-lg bg-amber-700 hover:bg-amber-600 text-white font-semibold"
                >
                  {t('tracker.followUpBtn')}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Gmail Reply Sync Suggestions (Human-Approved + 1-Click Undo) */}
      {(syncNotice || undoMove || gmailSuggestions.length > 0) && (
        <div className="space-y-2.5">
          {undoMove && (
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 rounded-xl bg-emerald-950/40 border border-emerald-700/50 text-xs text-emerald-200">
              <span>
                Moved <strong>{undoMove.company}</strong> from <strong>{undoMove.previous_status}</strong> to <strong>{undoMove.new_status}</strong>.
              </span>
              <button
                type="button"
                onClick={handleUndoStageMove}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-800/70 hover:bg-emerald-700 text-white font-semibold"
              >
                <RotateCcw className="w-3 h-3" />
                Undo Move
              </button>
            </div>
          )}
          {syncNotice && (
            <div className="flex items-center justify-between gap-2 px-4 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-300">
              <span>{syncNotice}</span>
              <button type="button" onClick={() => setSyncNotice(null)} className="text-slate-500 hover:text-white" aria-label="Dismiss notice">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
          {gmailSuggestions.map((s) => (
            <div
              key={`${s.application_id}-${s.suggested_status}`}
              className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl bg-sky-950/35 border border-sky-700/50 text-xs"
            >
              <div className="space-y-0.5 min-w-0">
                <div className="text-sky-200 font-semibold">
                  {s.company} — {s.role}: <span className="text-slate-400">{s.current_status}</span> &rarr; <span className="text-emerald-300">{s.suggested_status}</span>
                  <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-sky-900/80 text-sky-200 border border-sky-700/50">
                    {Math.round(s.confidence * 100)}% · {s.matched_signal}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400 truncate">
                  {s.email_subject} — {s.email_snippet}
                </div>
                {(s.detected_interview_datetime || s.detected_meeting_link) && (
                  <div className="flex flex-wrap items-center gap-2 pt-1 text-[11px] text-emerald-300">
                    {s.detected_interview_datetime && <span>Detected slot: <strong>{s.detected_interview_datetime}</strong></span>}
                    {s.detected_meeting_link && (
                      <a href={s.detected_meeting_link} target="_blank" rel="noopener noreferrer" className="underline text-cyan-300">
                        Meeting Link
                      </a>
                    )}
                  </div>
                )}
              </div>
              <div className="flex items-center gap-1.5 flex-shrink-0">
                <button
                  type="button"
                  onClick={() => handleApproveSuggestion(s)}
                  className="px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white font-semibold"
                >
                  Approve Move
                </button>
                {s.detected_interview_datetime && (
                  <button
                    type="button"
                    onClick={async () => {
                      await handleApproveSuggestion(s);
                      const found = applications.find((a) => a.id === s.application_id);
                      if (found) {
                        openInterviewModal(
                          { ...found, interview_date: s.detected_interview_datetime || found.interview_date, notes: s.detected_meeting_link ? `${found.notes || ''}\nMeeting: ${s.detected_meeting_link}`.trim() : found.notes },
                          true
                        );
                      }
                    }}
                    className="px-3 py-1.5 rounded-lg bg-cyan-700 hover:bg-cyan-600 text-white font-semibold"
                  >
                    Approve &amp; Calendar
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setGmailSuggestions((prev) => prev.filter((item) => item.application_id !== s.application_id))}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                >
                  Dismiss
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {activeView === 'contacts' ? (
        <ContactsCrmPanel applications={applications} />
      ) : (
        <>
      {/* Mobile Swipe Peek Hint */}
      <div className="text-center text-[11px] text-slate-400 font-medium">
        &larr; Scroll horizontally or drag cards across all 8 hiring stages &rarr;
      </div>

      {/* 8-Column Kanban Board with Drag-and-Drop + Smooth Horizontal Scroll */}
      <div className="snap-x snap-mandatory flex overflow-x-auto space-x-3.5 pb-4">
        {KANBAN_STAGES.map((stage, stageIdx) => {
          const colApps = applications.filter((a) => normalizeStage(a.status) === stage);
          const isDropTarget = dragOverStage === stage;

          return (
            <div
              key={stage}
              data-testid={`kanban-column-${stage}`}
              data-stage={stage}
              onDragOver={(e) => handleColumnDragOver(e, stage)}
              onDragEnter={(e) => handleColumnDragOver(e, stage)}
              onDragLeave={() => {
                if (dragOverStage === stage) setDragOverStage(null);
              }}
              onDrop={(e) => handleColumnDrop(e, stage)}
              className={`snap-center w-[82vw] sm:w-72 flex-shrink-0 rounded-2xl p-3 flex flex-col min-h-[540px] transition-all border ${
                isDropTarget
                  ? 'bg-emerald-950/25 border-emerald-400 ring-2 ring-emerald-500/40 shadow-lg shadow-emerald-500/10'
                  : stage === 'Rejected'
                  ? 'bg-rose-950/15 border-rose-900/40'
                  : 'bg-slate-900/65 border-slate-800/80'
              }`}
            >
              {/* Column Header */}
              <div className="flex items-center justify-between pb-3 mb-3 border-b border-slate-800">
                <div className="flex items-center gap-1.5">
                  <span className={`text-[11px] font-bold px-2 py-0.5 rounded-full border ${stageBadgeStyles[stage]}`}>
                    {t(`stage.${stage}`, stage)}
                  </span>
                </div>
                <span className="text-xs font-semibold text-slate-400 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
                  {colApps.length}
                </span>
              </div>

              {/* Cards */}
              <div className="space-y-3 flex-1 overflow-y-auto pr-0.5">
                {colApps.map((app) => {
                  const isDraggingThis = draggingAppId === app.id;
                  const isCvBusy = cvBusyId === app.id;

                  return (
                    <div
                      key={app.id}
                      draggable
                      data-testid={`kanban-card-${app.id}`}
                      data-app-id={app.id}
                      onDragStart={(e) => handleDragStartCard(e, app.id)}
                      onDragEnd={handleDragEndCard}
                      className={`bg-slate-950 p-3.5 rounded-xl border transition-all space-y-2.5 shadow-sm cursor-grab active:cursor-grabbing ${
                        isDraggingThis
                          ? 'opacity-45 border-emerald-400 scale-[0.98]'
                          : 'border-slate-800/90 hover:border-slate-600'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-1">
                        <div className="flex items-start gap-1.5 min-w-0">
                          <GripVertical className="w-3.5 h-3.5 text-slate-600 flex-shrink-0 mt-0.5" />
                          <div className="min-w-0">
                            <h4 className="text-xs font-bold text-white line-clamp-2 leading-snug">{app.role}</h4>
                            <span className="text-[11px] text-emerald-400 font-medium block truncate mt-0.5">{app.company}</span>
                          </div>
                        </div>

                        {app.match_score != null && (
                          <span
                            className={`text-[10px] font-bold px-2 py-0.5 rounded-full border flex-shrink-0 ${
                              app.match_score >= 80
                                ? 'bg-emerald-950/60 text-emerald-400 border-emerald-800'
                                : 'bg-amber-950/60 text-amber-400 border-amber-800'
                            }`}
                          >
                            {app.match_score}%
                          </span>
                        )}
                      </div>

                      {/* Portal & Salary estimate */}
                      <div className="flex items-center justify-between gap-1 text-[10px] text-slate-400">
                        <span className="uppercase font-semibold px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800">
                          {app.portal || 'portal'}
                        </span>
                        {app.salary_estimate && (
                          <span className="text-emerald-400 font-medium truncate flex items-center gap-0.5">
                            <DollarSign className="w-3 h-3" />
                            {app.salary_estimate}
                          </span>
                        )}
                      </div>

                      {/* Interview Date & Recruiter/Follow-up badges if present */}
                      {app.interview_date && (
                        <div className="flex items-center gap-1.5 text-[10px] text-purple-300 bg-purple-950/40 border border-purple-800/50 px-2 py-1 rounded-lg">
                          <Clock className="w-3 h-3 text-purple-400 flex-shrink-0" />
                          <span className="truncate">Interview: {app.interview_date}</span>
                        </div>
                      )}
                      {(app.recruiter_name || app.follow_up_date) && (
                        <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-slate-300">
                          {app.recruiter_name && (
                            <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 truncate max-w-[140px]">
                              HR: {app.recruiter_name}
                            </span>
                          )}
                          {app.follow_up_date && (
                            <span className="px-1.5 py-0.5 rounded bg-amber-950/40 border border-amber-800/50 text-amber-300">
                              Follow-up: {app.follow_up_date}
                            </span>
                          )}
                        </div>
                      )}

                      {/* Notes snippet */}
                      {app.notes && (
                        <p className="text-[10px] text-slate-400 line-clamp-2 bg-slate-900/40 p-1.5 rounded border border-slate-800/60 leading-relaxed">
                          {app.notes}
                        </p>
                      )}

                      {/* Contextual Stage Action Banner */}
                      {stage === 'Assessment / Case' && (
                        <button
                          type="button"
                          onClick={() => setAssessmentApp(app)}
                          className="w-full py-1.5 px-2.5 rounded-lg bg-sky-950/70 hover:bg-sky-900/80 border border-sky-700/60 text-sky-200 text-[11px] font-semibold flex items-center justify-center gap-1.5"
                        >
                          <ClipboardCheck className="w-3.5 h-3.5" /> {t('tracker.assessmentBtn')}
                        </button>
                      )}
                      {(stage === 'HR Screening' || stage === 'Technical / Role Interview' || stage === 'Cultural Fit / Final Round') && (
                        <div className="flex gap-1.5">
                          <button
                            type="button"
                            onClick={() => setPrepModalApp(app)}
                            className="flex-1 py-1.5 px-2 rounded-lg bg-indigo-950/70 hover:bg-indigo-900/80 border border-indigo-700/60 text-indigo-200 text-[10px] font-semibold flex items-center justify-center gap-1"
                          >
                            <Sparkles className="w-3 h-3" /> {t('tracker.prepInterviewBtn')}
                          </button>
                          <button
                            type="button"
                            onClick={() => openInterviewModal(app, true)}
                            className="py-1.5 px-2 rounded-lg bg-emerald-950/70 hover:bg-emerald-900/80 border border-emerald-700/60 text-emerald-200 text-[10px] font-semibold flex items-center gap-1"
                            title="Schedule Interview + T-24h Prep Reminder"
                          >
                            <CalendarPlus className="w-3 h-3" />
                          </button>
                        </div>
                      )}
                      {stage === 'Offer' && (
                        <button
                          type="button"
                          onClick={() => setOfferApp(app)}
                          className="w-full py-1.5 px-2.5 rounded-lg bg-emerald-950/70 hover:bg-emerald-900/80 border border-emerald-700/60 text-emerald-200 text-[11px] font-semibold flex items-center justify-center gap-1.5"
                        >
                          <Award className="w-3.5 h-3.5" /> {t('tracker.offerBtn')}
                        </button>
                      )}
                      {stage === 'Rejected' && (
                        <button
                          type="button"
                          onClick={() => setRejectionApp(app)}
                          className="w-full py-1.5 px-2.5 rounded-lg bg-amber-950/70 hover:bg-amber-900/80 border border-amber-700/60 text-amber-200 text-[11px] font-semibold flex items-center justify-center gap-1.5"
                        >
                          <AlertTriangle className="w-3.5 h-3.5" /> {t('tracker.rejectionBtn')}
                        </button>
                      )}

                      {/* Card Actions: Crisp Single-Row Action Bar + Stage Shift */}
                      <div className="flex items-center justify-between gap-1 pt-2 border-t border-slate-800/70 text-[10px]">
                        <div className="flex items-center gap-1 min-w-0 flex-wrap">
                          {/* Gmail Dispatch Button */}
                          <button
                            type="button"
                            onClick={() => setEmailModalApp(app)}
                            title={lang === 'ka' ? 'წერილის დრაფტი / Gmail გაგზავნა' : 'Draft Mail / Send via Gmail'}
                            aria-label={`${t('tracker.draftMail')} — ${app.role} at ${app.company}`}
                            className="h-7 px-2 rounded-lg bg-rose-950/60 hover:bg-rose-800/70 border border-rose-800/60 text-rose-200 font-semibold transition-colors inline-flex items-center gap-1"
                          >
                            <Mail className="w-3 h-3 flex-shrink-0" aria-hidden="true" />
                            <span className="truncate">{t('tracker.draftMail')}</span>
                          </button>

                          {/* See Original Job Posting */}
                          {app.url && /^https?:\/\//i.test(app.url) && !app.url.includes('portal.local') && (
                            <a
                              href={app.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              title={t('tracker.seeJob')}
                              aria-label={`${t('tracker.seeJob')} — ${app.role} at ${app.company}`}
                              className="h-7 px-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold transition-colors inline-flex items-center gap-1"
                            >
                              <ExternalLink className="w-3 h-3 flex-shrink-0" aria-hidden="true" />
                              <span className="truncate">{t('tracker.seeJob')}</span>
                            </a>
                          )}

                          {/* Authenticated Download / Auto-Generate Tailored ATS PDF CV */}
                          <button
                            type="button"
                            disabled={isCvBusy}
                            onClick={() => void handleDownloadOrGenerateTailoredCv(app)}
                            title={isCvBusy ? t('tracker.generatingCv') : t('tracker.downloadCv')}
                            aria-label={`${t('tracker.downloadCv')} — ${app.role} at ${app.company}`}
                            className="h-7 w-7 rounded-lg bg-sky-950/50 hover:bg-sky-800/60 border border-sky-800/50 text-sky-300 transition-colors inline-flex items-center justify-center disabled:opacity-50"
                          >
                            {isCvBusy ? (
                              <RefreshCw className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                            ) : (
                              <Download className="w-3.5 h-3.5" aria-hidden="true" />
                            )}
                          </button>

                          {/* Interview Copilot Icon */}
                          <button
                            type="button"
                            onClick={() => setPrepModalApp(app)}
                            title={t('tracker.prepInterviewBtn')}
                            aria-label={`${t('tracker.prepInterviewBtn')} — ${app.role} at ${app.company}`}
                            className="h-7 w-7 rounded-lg hover:bg-slate-800 text-indigo-400 hover:text-indigo-300 transition-colors inline-flex items-center justify-center"
                          >
                            <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>

                          {/* +5 Day Follow-Up Draft Button */}
                          {(stage === 'Applied' || stage === 'HR Screening') && (
                            <button
                              type="button"
                              disabled={followUpBusyId === app.id}
                              onClick={() => handleDraftFollowUp(app)}
                              title={t('tracker.followUpBtn')}
                              aria-label={`${t('tracker.followUpBtn')} — ${app.role} at ${app.company}`}
                              className="h-7 w-7 rounded-lg hover:bg-slate-800 text-amber-400 hover:text-amber-300 transition-colors inline-flex items-center justify-center disabled:opacity-40"
                            >
                              <Send className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          )}

                          {/* Notes / Date Edit */}
                          <button
                            type="button"
                            onClick={() => openInterviewModal(app)}
                            title={lang === 'ka' ? 'ინტერვიუს თარიღი და შენიშვნები' : 'Edit Notes & Interview Date'}
                            aria-label={`Edit notes and interview date for ${app.role} at ${app.company}`}
                            className="h-7 w-7 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-white transition-colors inline-flex items-center justify-center"
                          >
                            <Calendar className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>

                          {/* Inline Delete Confirm */}
                          {confirmDeleteId === app.id ? (
                            <div className="flex items-center gap-1">
                              <button
                                type="button"
                                onClick={() => handleDelete(app.id)}
                                aria-label={`Confirm delete ${app.role} at ${app.company}`}
                                className="px-2 py-1 rounded bg-rose-700 hover:bg-rose-600 text-[10px] font-bold text-white"
                              >
                                {lang === 'ka' ? 'წაშლა' : 'Delete'}
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteId(null)}
                                aria-label="Cancel delete"
                                className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300"
                              >
                                {lang === 'ka' ? 'გაუქმება' : 'Cancel'}
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(app.id)}
                              title={lang === 'ka' ? 'დაფიდან ამოშლა' : 'Remove from board'}
                              aria-label={`Remove ${app.role} at ${app.company} from board`}
                              className="h-7 w-7 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-rose-400 transition-colors inline-flex items-center justify-center"
                            >
                              <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          )}
                        </div>

                        {/* 1-Click Stage Shift Arrows */}
                        <div className="flex items-center gap-0.5 flex-shrink-0">
                          {stageIdx > 0 && (
                            <button
                              type="button"
                              onClick={() => handleStageShift(app.id, stage, 'backward')}
                              title={`${lang === 'ka' ? 'დაბრუნება:' : 'Move back to'} ${t(`stage.${KANBAN_STAGES[stageIdx - 1]}`, KANBAN_STAGES[stageIdx - 1])}`}
                              aria-label={`Move ${app.role} back to ${KANBAN_STAGES[stageIdx - 1]}`}
                              className="h-7 w-7 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-white transition-colors inline-flex items-center justify-center"
                            >
                              <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          )}
                          {stageIdx < KANBAN_STAGES.length - 1 && (
                            <button
                              type="button"
                              onClick={() => handleStageShift(app.id, stage, 'forward')}
                              title={`${lang === 'ka' ? 'გადატანა:' : 'Advance to'} ${t(`stage.${KANBAN_STAGES[stageIdx + 1]}`, KANBAN_STAGES[stageIdx + 1])}`}
                              aria-label={`Advance ${app.role} to ${KANBAN_STAGES[stageIdx + 1]}`}
                              className="h-7 w-7 rounded-lg hover:bg-slate-800 text-sky-400 hover:text-sky-300 transition-colors inline-flex items-center justify-center"
                            >
                              <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}

                {colApps.length === 0 && (
                  <div className="text-center py-12 text-xs text-slate-600 italic">
                    {t('tracker.noVacanciesIn')} {t(`stage.${stage}`, stage)}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
        </>
      )}

      {/* Interview Prep Modal */}
      {prepModalApp && (
        <InterviewPrepModal
          isOpen={Boolean(prepModalApp)}
          onClose={() => setPrepModalApp(null)}
          appId={prepModalApp.id}
          companyName={prepModalApp.company}
          jobTitle={prepModalApp.role}
          initialRoundType={STAGE_TO_ROUND[normalizeStage(prepModalApp.status)] || 'HR_SCREEN'}
        />
      )}

      {/* Take-Home Assessment / Case Study Copilot */}
      <AssessmentWorkspaceModal app={assessmentApp} onClose={() => setAssessmentApp(null)} />

      {/* Rejection Post-Mortem Drawer */}
      <RejectionPostMortemModal app={rejectionApp} onClose={() => setRejectionApp(null)} onUpdated={loadApps} />

      {/* Offer & Negotiation / Side-by-Side Offer Comparator */}
      <OfferNegotiationModal
        app={offerApp}
        compareOnly={compareOffersOpen && !offerApp}
        onClose={() => {
          setOfferApp(null);
          setCompareOffersOpen(false);
        }}
      />

      {/* Gmail Email Dispatch Modal */}
      {emailModalApp && (
        <EmailDispatchModal
          isOpen={Boolean(emailModalApp)}
          onClose={() => setEmailModalApp(null)}
          appId={emailModalApp.id}
          companyName={emailModalApp.company}
          jobTitle={emailModalApp.role}
          cvPdfPath={emailModalApp.cv_pdf_url}
          onEmailSent={loadApps}
        />
      )}

      {/* Interview Date, Notes & Google Calendar Modal */}
      {editingApp && (
        <div
          data-testid="interview-calendar-modal"
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-in fade-in overflow-y-auto"
        >
          <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-xl max-h-[92vh] overflow-y-auto p-6 space-y-4 shadow-2xl my-auto">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-sm font-bold text-white">
                  {lang === 'ka' ? 'აპლიკაციის რედაქტირება, შენიშვნები და კალენდარი' : 'Edit Application, Notes & Google Calendar'}
                </h3>
                <span className="text-xs text-slate-400">{modalRole || editingApp.role} • {modalCompany || editingApp.company}</span>
              </div>
              <button type="button" onClick={() => setEditingApp(null)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            {calendarPrompted && (
              <div className="bg-emerald-950/35 border border-emerald-700/50 rounded-xl p-3 flex items-start gap-2.5 text-xs text-emerald-200">
                <CalendarPlus className="w-4 h-4 text-emerald-400 flex-shrink-0 mt-0.5" />
                <div>
                  <div className="font-semibold text-emerald-300">Moved to Interview Stage — Add to Google Calendar?</div>
                  <p className="text-[11px] text-emerald-200/80 mt-0.5">
                    Pick your interview date/time below and sync directly to Google Calendar so you never miss a screen or technical round.
                  </p>
                </div>
              </div>
            )}

            <div className="space-y-3.5 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">{lang === 'ka' ? 'კომპანია' : 'Company'}</label>
                  <input
                    type="text"
                    value={modalCompany}
                    onChange={(e) => setModalCompany(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2 text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">{lang === 'ka' ? 'პოზიცია' : 'Role'}</label>
                  <input
                    type="text"
                    value={modalRole}
                    onChange={(e) => setModalRole(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2 text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">{lang === 'ka' ? 'ეტაპი' : 'Stage'}</label>
                  <select
                    value={modalStatus}
                    onChange={(e) => setModalStatus(e.target.value as KanbanStage)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2 text-slate-200 focus:outline-none focus:border-emerald-500"
                  >
                    {KANBAN_STAGES.map((st) => (
                      <option key={st} value={st}>{t(`stage.${st}`, st)}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">{lang === 'ka' ? 'სასურველი ხელფასი' : 'Expected Salary'}</label>
                  <input
                    type="text"
                    value={modalSalaryExpected}
                    onChange={(e) => setModalSalaryExpected(e.target.value)}
                    placeholder="e.g. $3,500 B2B"
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2 text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">{lang === 'ka' ? 'შემოთავაზებული' : 'Offered Salary'}</label>
                  <input
                    type="text"
                    value={modalSalaryOffered}
                    onChange={(e) => setModalSalaryOffered(e.target.value)}
                    placeholder="e.g. €4,000/mo"
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2 text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">{lang === 'ka' ? 'რეკრუტერი' : 'Recruiter Name'}</label>
                  <input
                    type="text"
                    value={modalRecruiterName}
                    onChange={(e) => setModalRecruiterName(e.target.value)}
                    placeholder="e.g. Nino HR"
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2 text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">{lang === 'ka' ? 'რეკრუტერის ელფოსტა' : 'Recruiter Email'}</label>
                  <input
                    type="email"
                    value={modalRecruiterEmail}
                    onChange={(e) => setModalRecruiterEmail(e.target.value)}
                    placeholder="hr@company.com"
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2 text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">{lang === 'ka' ? 'Follow-up თარიღი' : 'Follow-Up Date'}</label>
                  <input
                    type="date"
                    value={modalFollowUpDate}
                    onChange={(e) => setModalFollowUpDate(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2 text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div className="sm:col-span-2">
                  <label className="block text-slate-400 uppercase font-semibold mb-1">Interview Date &amp; Time</label>
                  <input
                    type="datetime-local"
                    value={modalInterviewDate}
                    onChange={(e) => setModalInterviewDate(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">Duration</label>
                  <select
                    value={modalDurationMins}
                    onChange={(e) => setModalDurationMins(Number(e.target.value))}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-slate-200 focus:outline-none focus:border-emerald-500"
                  >
                    <option value={30}>30 min</option>
                    <option value={45}>45 min</option>
                    <option value={60}>60 min</option>
                    <option value={90}>90 min</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-slate-400 uppercase font-semibold mb-1">Technical Notes / Feedback</label>
                <textarea
                  rows={4}
                  value={modalNotes}
                  onChange={(e) => setModalNotes(e.target.value)}
                  placeholder="Record interviewer names, questions asked, coding round feedback..."
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-slate-200 focus:outline-none focus:border-emerald-500"
                />
              </div>

              {modalSaveErr && (
                <div className="p-2.5 rounded-lg bg-rose-950/50 border border-rose-800 text-rose-300 text-[11px]">
                  {modalSaveErr}
                </div>
              )}

              {/* Google Calendar Integration Bar */}
              <div className="bg-slate-950 border border-slate-800 rounded-xl p-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-[11px]">
                    <span className={`w-2 h-2 rounded-full ${calendarStatus?.connected ? 'bg-emerald-400' : 'bg-cyan-400'}`} />
                    <span className="text-slate-300 font-medium">
                      {calendarStatus?.connected
                        ? `Google Calendar OAuth connected (${calendarStatus.email})`
                        : 'Google Calendar: Instant 1-click link & .ics invite ready (no setup needed)'}
                    </span>
                  </div>
                  {!calendarStatus?.connected && calendarStatus?.google_oauth_configured && (
                    <button
                      type="button"
                      onClick={handleConnectGoogleAccount}
                      className="text-[11px] font-semibold text-emerald-400 hover:text-emerald-300 underline"
                    >
                      Connect Google OAuth
                    </button>
                  )}
                </div>

                <label className="flex items-center gap-2 text-[11px] text-emerald-300 pt-1">
                  <input
                    type="checkbox"
                    checked={createPrepBlock}
                    onChange={(e) => setCreatePrepBlock(e.target.checked)}
                  />
                  <span>Also schedule a T-24h 45-min Interview Prep &amp; Mock Drill reminder block</span>
                </label>

                {calendarErr && <p className="text-[11px] text-rose-400">{calendarErr}</p>}

                {calendarResult && (
                  <div className="text-[11px] text-emerald-300 bg-emerald-950/30 border border-emerald-800/50 rounded-lg p-2 flex flex-wrap items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                      {calendarResult.message}
                    </span>
                    <a
                      href={calendarResult.html_link || calendarResult.google_calendar_template_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-semibold text-emerald-300 underline"
                    >
                      <span>Open Google Calendar</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleSyncToGoogleCalendar}
                    disabled={calendarBusy}
                    data-testid="btn-add-google-calendar"
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-700/20 hover:bg-emerald-700/30 border border-emerald-500/40 text-emerald-300 font-semibold transition-all disabled:opacity-50"
                  >
                    <CalendarPlus className="w-4 h-4" />
                    <span>{calendarBusy ? 'Syncing...' : 'Add to Google Calendar'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => editingApp && downloadApplicationCalendarIcs(editingApp.id, 'interview', modalDurationMins).catch(() => {})}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold transition-all"
                    title="Download universal .ics file (works with Google Calendar, Apple Calendar & Outlook)"
                  >
                    <Download className="w-3.5 h-3.5 text-cyan-400" />
                    <span>.ics Invite</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => editingApp && downloadApplicationCalendarIcs(editingApp.id, 'followup', 20).catch(() => {})}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold transition-all"
                    title="Download a +5-day follow-up reminder invite (.ics)"
                  >
                    <Clock className="w-3.5 h-3.5 text-amber-400" />
                    <span>Follow-up (+5d)</span>
                  </button>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setEditingApp(null)}
                    className="px-4 py-2 rounded-lg text-slate-400 hover:text-white"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={modalSaveBusy}
                    onClick={handleSaveInterviewModal}
                    className="px-5 py-2 rounded-lg bg-gradient-to-r from-emerald-700 to-teal-700 hover:from-emerald-700 hover:to-teal-500 text-white font-semibold disabled:opacity-50"
                  >
                    {modalSaveBusy
                      ? lang === 'ka' ? 'ინახება...' : 'Saving...'
                      : lang === 'ka' ? 'ცვლილებების შენახვა' : 'Save Changes'}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Add Application Modal */}
      {isAddModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-in fade-in">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-lg p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-base font-bold text-white flex items-center gap-2">
                <Building2 className="w-5 h-5 text-sky-400" />
                Add New Tracked Application
              </h3>
              <button onClick={() => setIsAddModalOpen(false)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleCreate} className="space-y-3.5 text-xs">
              {([
                { label: 'Company Name', value: newCompany, set: setNewCompany, placeholder: 'e.g. MacPaw, Rooms Hotel, TBC', req: true },
                { label: 'Role Title', value: newRole, set: setNewRole, placeholder: 'e.g. Customer Support Specialist, Financial Analyst, Software Engineer', req: true },
                { label: 'Job URL', value: newUrl, set: setNewUrl, placeholder: 'https://...', mono: true },
              ]).map((f) => (
                <div key={f.label}>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">{f.label}</label>
                  <input
                    type="text"
                    required={f.req}
                    value={f.value}
                    onChange={(e) => f.set(e.target.value)}
                    placeholder={f.placeholder}
                    className={`w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-slate-200 focus:outline-none focus:border-emerald-500 ${f.mono ? 'font-mono text-[11px]' : ''}`}
                  />
                </div>
              ))}

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">Pipeline Stage</label>
                  <select value={newStatus} onChange={(e) => setNewStatus(e.target.value as KanbanStage)} className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-slate-200 focus:outline-none">
                    {KANBAN_STAGES.map((st) => <option key={st} value={st}>{st}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">Portal Source</label>
                  <input type="text" value={newPortal} onChange={(e) => setNewPortal(e.target.value)} placeholder="Jobs.ge, Djinni, etc." className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-slate-200 focus:outline-none" />
                </div>
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">Match Score %</label>
                  <input type="number" min="0" max="100" value={newScore} onChange={(e) => setNewScore(parseInt(e.target.value) || 0)} className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-slate-200 focus:outline-none" />
                </div>
                <div>
                  <label className="block text-slate-400 uppercase font-semibold mb-1">Estimated Salary</label>
                  <input type="text" value={newSalary} onChange={(e) => setNewSalary(e.target.value)} placeholder="e.g. 5,000-7,000 GEL" className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-slate-200 focus:outline-none" />
                </div>
              </div>

              <div>
                <label className="block text-slate-400 uppercase font-semibold mb-1">Initial Notes</label>
                <textarea rows={2} value={newNotes} onChange={(e) => setNewNotes(e.target.value)} placeholder="Notes, hiring manager name, or referral..." className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-slate-200 focus:outline-none" />
              </div>

              {createErr && (
                <div className="p-2.5 rounded-lg bg-rose-950/50 border border-rose-800 text-rose-300 text-[11px]">
                  {createErr}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setIsAddModalOpen(false)} className="px-4 py-2 rounded-lg text-slate-400 hover:text-white">Cancel</button>
                <button type="submit" disabled={createBusy} className="px-5 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-500 text-white font-semibold disabled:opacity-50">
                  {createBusy ? (lang === 'ka' ? 'ინახება...' : 'Saving...') : 'Save to Pipeline'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Quick Interview Prep from Pasted JD Modal */}
      {quickJdPrepOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm">
          <div className="bg-slate-900 border border-indigo-700/60 rounded-2xl w-full max-w-lg p-6 space-y-4 shadow-2xl text-xs">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-base font-bold text-white flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-indigo-400" />
                <span>{lang === 'ka' ? 'ინტერვიუს მომზადება ვაკანსიის ტექსტიდან' : 'Launch Interview Prep & Mock Coach from Pasted JD'}</span>
              </h3>
              <button type="button" onClick={() => setQuickJdPrepOpen(false)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>
            {quickJdErr && (
              <div className="p-2.5 rounded-lg bg-rose-950/50 border border-rose-800 text-rose-200">{quickJdErr}</div>
            )}
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!quickJdCompany.trim() || !quickJdRole.trim()) return;
                setQuickJdBusy(true);
                setQuickJdErr(null);
                try {
                  const res = await prepareInterviewFromJd({
                    company: quickJdCompany.trim(),
                    role: quickJdRole.trim(),
                    job_description: quickJdText.trim(),
                    round_type: quickJdRound,
                    language: lang,
                  });
                  await loadApps();
                  setQuickJdPrepOpen(false);
                  setPrepModalApp({
                    id: String(res.application_id),
                    company: res.company,
                    role: res.role,
                    portal: 'custom',
                    url: '',
                    status: 'HR Screening',
                  });
                  setQuickJdCompany('');
                  setQuickJdRole('');
                  setQuickJdText('');
                } catch (err: any) {
                  setQuickJdErr(err?.message || 'Failed to prepare interview pack');
                } finally {
                  setQuickJdBusy(false);
                }
              }}
              className="space-y-3"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 font-semibold mb-1">{lang === 'ka' ? 'კომპანია' : 'Company'}</label>
                  <input
                    required
                    value={quickJdCompany}
                    onChange={(e) => setQuickJdCompany(e.target.value)}
                    placeholder="e.g. CloudPay EU / TBC Bank"
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2.5 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 font-semibold mb-1">{lang === 'ka' ? 'პოზიცია' : 'Target Role'}</label>
                  <input
                    required
                    value={quickJdRole}
                    onChange={(e) => setQuickJdRole(e.target.value)}
                    placeholder="e.g. Backend Python Engineer"
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2.5 text-white"
                  />
                </div>
              </div>
              <div>
                <label className="block text-slate-300 font-semibold mb-1">{lang === 'ka' ? 'ინტერვიუს ეტაპი' : 'Interview Round'}</label>
                <select
                  value={quickJdRound}
                  onChange={(e) => setQuickJdRound(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2.5 text-white"
                >
                  <option value="HR_SCREEN">{lang === 'ka' ? 'HR გასაუბრება (B2B / Remote / ანაზღაურება)' : 'HR Screening (Georgia Remote / B2B / Rates)'}</option>
                  <option value="TECH_INTERVIEW">{lang === 'ka' ? 'ტექნიკური / პროფილური ინტერვიუ' : 'Technical / Domain Interview'}</option>
                  <option value="ASSESSMENT_CASE">{lang === 'ka' ? 'დავალება / ქეის-ინტერვიუ' : 'Assessment / Case Study'}</option>
                  <option value="CULTURAL_FIT">{lang === 'ka' ? 'გუნდთან შეხვედრა (STAR)' : 'Behavioral / Cultural Fit (STAR)'}</option>
                  <option value="FINAL_ROUND">{lang === 'ka' ? 'ფინალური რაუნდი' : 'Final / Hiring Manager Round'}</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-300 font-semibold mb-1">{lang === 'ka' ? 'ვაკანსიის აღწერა (JD)' : 'Job Description (Paste full JD)'}</label>
                <textarea
                  rows={5}
                  value={quickJdText}
                  onChange={(e) => setQuickJdText(e.target.value)}
                  placeholder={lang === 'ka' ? 'ჩასვით ვაკანსიის მოთხოვნები და პასუხისმგებლობები...' : 'Paste requirements, stack, remote/B2B expectations...'}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2.5 text-white"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setQuickJdPrepOpen(false)} className="px-4 py-2 rounded-lg text-slate-400 hover:text-white">
                  {lang === 'ka' ? 'გაუქმება' : 'Cancel'}
                </button>
                <button type="submit" disabled={quickJdBusy} className="px-5 py-2 rounded-lg bg-indigo-700 hover:bg-indigo-600 text-white font-semibold disabled:opacity-50">
                  {quickJdBusy
                    ? lang === 'ka' ? 'მზადდება...' : 'Preparing...'
                    : lang === 'ka' ? 'ინტერვიუს პაკეტის შექმნა' : 'Generate Prep Pack & Coach'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
