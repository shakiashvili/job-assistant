import React, { useState, useEffect } from 'react';
import {
  LayoutDashboard,
  Compass,
  FileText,
  User,
  Calendar,
  TrendingUp,
  CheckCircle2,
  AlertTriangle,
  Sparkles,
  Bookmark,
  RefreshCw,
  ArrowRight,
  Cpu,
  Database,
  Mail,
  ExternalLink,
  CalendarPlus,
} from 'lucide-react';
import { fetchCandidateAnalytics, fetchIntegrationsStatus } from '../services/api';
import { CandidateAnalyticsResponse, UserProfile } from '../types';
import { NavTab } from './Navbar';
import { WeeklyMomentumFunnelWidget } from './GrowthWidgets';
import { useLanguage } from '../contexts/LanguageContext';

interface DashboardHomeProps {
  user: UserProfile;
  onNavigate: (tab: NavTab) => void;
}

export const DashboardHome: React.FC<DashboardHomeProps> = ({ user, onNavigate }) => {
  const { lang, t } = useLanguage();
  const isKa = lang === 'ka';
  const [analytics, setAnalytics] = useState<CandidateAnalyticsResponse | null>(null);
  const [integrations, setIntegrations] = useState<Awaited<ReturnType<typeof fetchIntegrationsStatus>> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, integ] = await Promise.all([
        fetchCandidateAnalytics(),
        fetchIntegrationsStatus().catch(() => null),
      ]);
      setAnalytics(data);
      if (integ) setIntegrations(integ);
    } catch (err: any) {
      setError(err?.message || 'Unable to load dashboard analytics');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAnalytics();
  }, []);

  if (loading && !analytics) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-28 rounded-2xl bg-slate-900/90 border border-slate-800" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="h-28 rounded-2xl bg-slate-900/80 border border-slate-800" />
          <div className="h-28 rounded-2xl bg-slate-900/80 border border-slate-800" />
          <div className="h-28 rounded-2xl bg-slate-900/80 border border-slate-800" />
          <div className="h-28 rounded-2xl bg-slate-900/80 border border-slate-800" />
        </div>
        <div className="h-56 rounded-2xl bg-slate-900/70 border border-slate-800" />
      </div>
    );
  }

  const completeness = analytics?.completeness_score ?? 0;
  const missingFields = analytics?.missing_fields ?? [];
  const tierBreakdown = analytics?.tier_breakdown ?? {};
  const upcomingInterviews = analytics?.upcoming_interviews ?? [];

  return (
    <div className="space-y-6">
      {/* Hero Greeting & Profile Completeness Meter */}
      <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-6 flex flex-col lg:flex-row lg:items-center justify-between gap-6">
        <div className="space-y-2 max-w-2xl">
          <div className="inline-flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider px-2.5 py-1 rounded-full bg-emerald-950 text-emerald-300 border border-emerald-800/70">
            <LayoutDashboard className="w-3.5 h-3.5" />
            <span>{t('dashboard.commandCenter')}</span>
          </div>
          <h1 className="text-xl sm:text-2xl font-extrabold text-white">
            {isKa ? 'კეთილი იყოს თქვენი დაბრუნება,' : 'Welcome back,'} {user.full_name || user.email}
          </h1>
          <p className="text-xs sm:text-sm text-slate-400">
            {t('dashboard.subtitle')}
          </p>
        </div>

        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-4">
          <div className="bg-slate-950 border border-slate-800 rounded-xl px-4 py-3 min-w-[240px] space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="text-slate-400 font-semibold">{t('dashboard.profileCompleteness')}</span>
              <span
                className={`font-extrabold ${
                  completeness >= 80
                    ? 'text-emerald-400'
                    : completeness >= 50
                    ? 'text-amber-300'
                    : 'text-rose-400'
                }`}
              >
                {completeness}%
              </span>
            </div>
            <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden">
              <div
                className={`h-full transition-all duration-500 ${
                  completeness >= 80
                    ? 'bg-emerald-500'
                    : completeness >= 50
                    ? 'bg-amber-500'
                    : 'bg-rose-500'
                }`}
                style={{ width: `${Math.min(100, Math.max(4, completeness))}%` }}
              />
            </div>
            <div className="flex items-center justify-between text-[11px] text-slate-300">
              <span>
                {analytics?.profile_uploaded
                  ? isKa ? 'CV / პროფილი სინქრონიზებულია' : 'CV / Profile Synced'
                  : isKa ? 'CV ჯერ არ ატვირთულა' : 'No CV uploaded yet'}
              </span>
              <button
                type="button"
                onClick={() => onNavigate('vault')}
                className="text-emerald-400 hover:text-emerald-300 font-semibold"
              >
                {analytics?.profile_uploaded
                  ? isKa ? 'პროფილის რედაქტირება' : 'Edit Vault'
                  : isKa ? 'CV-ის ატვირთვა' : 'Upload CV'} →
              </button>
            </div>
          </div>

          <button
            type="button"
            onClick={loadAnalytics}
            disabled={loading}
            className="flex items-center justify-center gap-1.5 px-3.5 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>{t('dashboard.refresh')}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-950/40 border border-rose-800 text-xs text-rose-200 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 flex-shrink-0 text-rose-400" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={loadAnalytics}
            className="px-3 py-1 rounded-lg bg-rose-800 hover:bg-rose-700 text-white font-semibold"
          >
            {isKa ? 'თავიდან ცდა' : 'Retry'}
          </button>
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <button
          type="button"
          onClick={() => onNavigate('audit')}
          className="text-left p-5 rounded-2xl bg-slate-900/90 border border-slate-800 hover:border-emerald-500/60 transition-all space-y-2"
        >
          <div className="flex items-center justify-between text-slate-300 text-xs font-semibold uppercase">
            <span>{t('dashboard.matchingJobs')}</span>
            <Compass className="w-4 h-4 text-emerald-400" aria-hidden="true" />
          </div>
          <div className="text-3xl font-extrabold text-white font-mono">{analytics?.matching_jobs_count ?? 0}</div>
          <div className="text-[11px] text-slate-300">
            {isKa ? 'დისტანციური B2B' : 'Remote B2B'}: <strong className="text-emerald-300">{analytics?.remote_b2b_matches_count ?? 0}</strong> &bull; {isKa ? 'საქართველო' : 'Georgia Local'}:{' '}
            <strong className="text-cyan-300">{analytics?.local_georgia_matches_count ?? 0}</strong> &bull; {isKa ? 'პირდაპირი' : 'Direct'}: {tierBreakdown.DIRECT ?? 0}
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('tracker')}
          className="text-left p-5 rounded-2xl bg-slate-900/90 border border-slate-800 hover:border-emerald-600/60 transition-all space-y-2"
        >
          <div className="flex items-center justify-between text-slate-400 text-xs font-semibold uppercase">
            <span>{t('dashboard.activePipeline')}</span>
            <TrendingUp className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-3xl font-extrabold text-white">{analytics?.active_applications_count ?? 0}</div>
          <div className="text-[11px] text-emerald-400 font-medium">
            {analytics?.applied_count ?? 0} {isKa ? 'გაგზავნილი' : 'submitted'} • {analytics?.response_rate_pct ?? 0}% {isKa ? 'გამოხმაურება' : 'response rate'}
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('tracker')}
          className="text-left p-5 rounded-2xl bg-slate-900/90 border border-slate-800 hover:border-indigo-600/60 transition-all space-y-2"
        >
          <div className="flex items-center justify-between text-slate-400 text-xs font-semibold uppercase">
            <span>{t('dashboard.interviewsOffers')}</span>
            <Calendar className="w-4 h-4 text-indigo-400" />
          </div>
          <div className="text-3xl font-extrabold text-white">{analytics?.interviews_count ?? 0}</div>
          <div className="text-[11px] text-indigo-300">
            {analytics?.offers_count ?? 0} {isKa ? 'შეთავაზება დაფიქსირებულია' : 'offer(s) recorded'}
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('audit')}
          className="text-left p-5 rounded-2xl bg-slate-900/90 border border-slate-800 hover:border-amber-600/60 transition-all space-y-2"
        >
          <div className="flex items-center justify-between text-slate-400 text-xs font-semibold uppercase">
            <span>{t('dashboard.savedBookmarks')}</span>
            <Bookmark className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-3xl font-extrabold text-white">{analytics?.saved_jobs_count ?? 0}</div>
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Cpu className="w-3 h-3 text-emerald-400" />
            <span>{analytics?.detected_industry || (isKa ? 'სფერო ავტო-დადგენილია' : 'Domain Auto-Detected')}</span>
          </div>
        </button>
      </div>

      {/* Actionable Checklist + Upcoming Interviews */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Missing Fields & Recommended Next Actions */}
        <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-white flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-emerald-400" />
              <span>{t('dashboard.nextActions')}</span>
            </h2>
            {missingFields.length === 0 && analytics?.profile_uploaded && (
              <span className="inline-flex items-center gap-1 text-[11px] text-emerald-400 font-semibold">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>{isKa ? 'პროფილი შევსებულია' : 'Profile Complete'}</span>
              </span>
            )}
          </div>

          {!analytics?.profile_uploaded ? (
            <div className="p-4 rounded-xl bg-amber-950/30 border border-amber-800/60 space-y-3">
              <p className="text-xs text-amber-200 leading-relaxed">
                {isKa ? (
                  <>
                    ატვირთეთ თქვენი CV (<code>.pdf</code>, <code>.docx</code>, <code>.md</code> ან <code>.txt</code>) პროფილის საცავში, რათა ვაკანსიების შერჩევა და მორგებული CV-ები ზუსტად თქვენს გამოცდილებას ეყრდნობოდეს.
                  </>
                ) : (
                  <>
                    Upload your CV (<code>.pdf</code>, <code>.docx</code>, <code>.md</code>, or <code>.txt</code>) in the
                    Profile Vault so matching, salary alignment, and tailored resume generation reflect your actual history.
                  </>
                )}
              </p>
              <button
                type="button"
                onClick={() => onNavigate('vault')}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-500 text-white text-xs font-semibold"
              >
                <User className="w-3.5 h-3.5" />
                <span>{isKa ? 'CV-ის ატვირთვა პროფილის საცავში' : 'Upload CV in Profile Vault'}</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          ) : missingFields.length > 0 ? (
            <div className="space-y-2.5">
              <p className="text-xs text-slate-400">
                {isKa
                  ? 'შეავსეთ დარჩენილი პროფილის ველები ვაკანსიებთან უფრო ზუსტი თანხვედრისთვის:'
                  : 'Complete these missing Ground Truth fields to eliminate application form gaps and improve match precision:'}
              </p>
              <div className="flex flex-wrap gap-2">
                {missingFields.map((field) => (
                  <button
                    key={field}
                    type="button"
                    onClick={() => onNavigate('vault')}
                    className="px-2.5 py-1 rounded-lg bg-amber-950/50 border border-amber-800/70 text-amber-200 text-xs hover:bg-amber-900/50"
                  >
                    + {isKa ? 'დაამატეთ' : 'Add'} {field}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <button
                type="button"
                onClick={() => onNavigate('audit')}
                className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 hover:border-emerald-500/60 text-left space-y-1 transition-all"
              >
                <div className="text-xs font-bold text-white flex items-center gap-1.5">
                  <Compass className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                  <span>{isKa ? 'პორტალების სკანირება' : 'Scan Live Portals'}</span>
                </div>
                <p className="text-[11px] text-slate-300">
                  {isKa ? 'მოძებნეთ და შეაფასეთ ქართული და დისტანციური ვაკანსიები.' : 'Fetch & score local Georgian & remote B2B roles.'}
                </p>
              </button>

              <button
                type="button"
                onClick={() => onNavigate('b2b')}
                className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 hover:border-cyan-500/60 text-left space-y-1 transition-all"
              >
                <div className="text-xs font-bold text-white flex items-center gap-1.5">
                  <TrendingUp className="w-3.5 h-3.5 text-cyan-400" aria-hidden="true" />
                  <span>{isKa ? '1% B2B და საათობრივი სარტყელი' : '1% B2B & Timezones'}</span>
                </div>
                <p className="text-[11px] text-slate-300">
                  {isKa ? 'დაითვალეთ წმინდა GEL/USD და UTC+4 გადაფარვა.' : 'Calculate net GEL/USD & UTC+4 remote overlap.'}
                </p>
              </button>

              <button
                type="button"
                onClick={() => onNavigate('variants')}
                className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 hover:border-emerald-500/60 text-left space-y-1 transition-all"
              >
                <div className="text-xs font-bold text-white flex items-center gap-1.5">
                  <FileText className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                  <span>{isKa ? 'CV სტუდიის გახსნა' : 'Open CV Studio'}</span>
                </div>
                <p className="text-[11px] text-slate-300">
                  {isKa ? 'დაარედაქტირეთ და ჩამოტვირთეთ ATS Word (.docx) + PDF.' : 'Edit sections live and export ATS Word (.docx) + PDF.'}
                </p>
              </button>
            </div>
          )}
        </div>

        {/* Upcoming Interviews */}
        <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-white flex items-center gap-2">
              <Calendar className="w-4 h-4 text-indigo-400" />
              <span>{t('dashboard.upcomingInterviews')}</span>
            </h2>
            <button
              type="button"
              onClick={() => onNavigate('tracker')}
              className="text-xs text-emerald-400 hover:text-emerald-300 font-semibold"
            >
              {t('dashboard.openTracker')} →
            </button>
          </div>

          {upcomingInterviews.length === 0 ? (
            <div className="p-6 rounded-xl bg-slate-950/80 border border-slate-800/80 text-center space-y-1.5">
              <p className="text-xs font-semibold text-slate-300">
                {isKa ? 'დაგეგმილი ინტერვიუები ჯერ არ არის' : 'No upcoming interview rounds scheduled'}
              </p>
              <p className="text-[11px] text-slate-500">
                {isKa
                  ? 'დაგეგმეთ ინტერვიუ კანბან ტრეკერიდან და ჩართეთ AI ინტერვიუს კოპილოტი.'
                  : 'Schedule an interview round from any card in the Kanban Tracker to unlock AI Interview Copilot prep.'}
              </p>
            </div>
          ) : (
            <div className="space-y-2.5">
              {upcomingInterviews.map((iv) => (
                <div
                  key={iv.id}
                  className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-3"
                >
                  <div>
                    <div className="text-xs font-bold text-white">{iv.round_type}</div>
                    <div className="text-[11px] text-indigo-300">
                      {iv.interviewer ? `Interviewer: ${iv.interviewer}` : `Application #${iv.application_id}`}
                    </div>
                  </div>
                  <div className="text-[11px] text-slate-400 font-mono">
                    {iv.scheduled_at ? new Date(iv.scheduled_at).toLocaleDateString() : 'TBD'}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Live Integrations & System Health */}
      {integrations && (
        <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-white flex items-center gap-2">
              <Database className="w-4 h-4 text-cyan-400" />
              <span>{t('dashboard.integrationsHealth')}</span>
            </h2>
            <span className="text-[11px] font-mono text-slate-400">
              DB: {integrations.database.integrity_ok ? 'OK' : 'Check'} • Migration {integrations.database.alembic_version} • FK Errors: {integrations.database.foreign_key_errors}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <div className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white flex items-center gap-1.5">
                  <CalendarPlus className="w-3.5 h-3.5 text-emerald-400" />
                  Google Calendar
                </span>
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-950 text-emerald-300 border border-emerald-800">
                  {integrations.google_calendar.oauth_connected ? 'OAuth Live' : '1-Click + .ics'}
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                Schedule interviews &amp; +5d follow-ups directly from Tracker cards.
              </p>
              <a
                href={integrations.google_calendar.test_event_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-400 hover:text-emerald-300"
              >
                <span>Test Google Calendar</span>
                <ExternalLink className="w-3 h-3" />
              </a>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white flex items-center gap-1.5">
                  <Mail className="w-3.5 h-3.5 text-cyan-400" />
                  Email &amp; Gmail
                </span>
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-cyan-950 text-cyan-300 border border-cyan-800">
                  {integrations.email.oauth_connected
                    ? 'Gmail OAuth'
                    : integrations.email.smtp_configured
                    ? 'SMTP Active'
                    : '.eml Ready'}
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                {integrations.email.oauth_connected || integrations.email.smtp_configured
                  ? 'Direct Gmail dispatch with attached tailored PDF/DOCX CV.'
                  : 'Prepares tailored cover letter + .eml draft with CV attached.'}
              </p>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white flex items-center gap-1.5">
                  <Cpu className="w-3.5 h-3.5 text-violet-400" />
                  AI Engine
                </span>
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-violet-950 text-violet-300 border border-violet-800">
                  {integrations.ai.connected ? integrations.ai.active_provider : 'Deterministic'}
                </span>
              </div>
              <p className="text-[11px] text-slate-400 truncate" title={integrations.ai.active_model}>
                Model: {integrations.ai.active_model}
              </p>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white flex items-center gap-1.5">
                  <User className="w-3.5 h-3.5 text-amber-400" />
                  Uploaded Profile
                </span>
                <span className={`text-[10px] px-2 py-0.5 rounded-full border ${
                  integrations.profile.uploaded
                    ? 'bg-emerald-950 text-emerald-300 border-emerald-800'
                    : 'bg-amber-950 text-amber-300 border-amber-800'
                }`}>
                  {integrations.profile.uploaded ? 'Active' : 'Upload Needed'}
                </span>
              </div>
              <p className="text-[11px] text-slate-400 truncate">
                {integrations.profile.uploaded
                  ? `${integrations.profile.skills_count} skills • ${integrations.profile.education_count} degrees synced`
                  : 'Upload CV/skills file before scanning portals.'}
              </p>
            </div>
          </div>
        </div>
      )}
      {/* Weekly Momentum Goal Ring & Hiring Conversion Funnel */}
      <WeeklyMomentumFunnelWidget onGoTracker={() => onNavigate('tracker')} />
    </div>
  );
};
