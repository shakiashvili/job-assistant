import { EligibilityReview } from './EligibilityReview';
import React, { useEffect, useState } from 'react';
import {
  Database,
  RefreshCw,
  Mail,
  Download,
  ExternalLink,
  Upload,
  Compass,
  Sparkles,
  Landmark,
  Target,
  Search,
  Star,
  Globe,
  X,
  Bell,
  Bookmark,
  Trash2,
  SlidersHorizontal,
  AlertTriangle,
  Send,
  ShieldCheck,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import { DbJobPosting, JobSearchParams, SavedSearchItem, NotificationItem, ScraperSourceHealthItem } from '../types';
import {
  BACKEND_ORIGIN,
  apiJson,
  addSkillToActionPlan,
  fetchDigestSettings,
  triggerSavedSearchDigest,
  updateDigestSettings,
} from '../services/api';
import { useLanguage } from '../contexts/LanguageContext';

export interface CandidateRoleHeaderInfo {
  full_name?: string;
  headline?: string;
  primary_role?: string;
  detected_industry?: string;
  adjacent_roles?: string[];
  education?: Array<{ degree?: string; field_of_study?: string; institution?: string }>;
  courses_and_certifications?: string[];
  experience_years?: number;
  target_seniority_label?: string;
  target_industry?: string;
}

export interface PreparedEmailPkg {
  company: string;
  title: string;
  recipient_email: string;
  subject: string;
  cover_letter: string;
  docx_filename: string;
  docx_url: string;
  pdf_filename: string;
  pdf_url: string;
  gmailUrl: string;
  gmail_draft_saved?: boolean;
  gmail_drafts_url?: string | null;
  attached_files?: string[];
  draft_error?: string | null;
}

interface DiscoveryFeedProps {
  candidateProfile: CandidateRoleHeaderInfo | null;
  visibleJobs: DbJobPosting[];
  profileUploaded: boolean;
  requiresProfile?: boolean;
  defaultPortals?: string[];
  onOpenProfileVault?: () => void;
  isScraping: boolean;
  selectedPortalFilter: string;
  onSelectPortalFilter: (portal: string) => void;
  dbStatusFilter: string;
  onSelectStatusFilter: (status: string) => void;
  tierTab?: 'ALL' | 'DIRECT' | 'ADJACENT' | 'PUBLIC_INTERNSHIP';
  onSelectTierTab?: (tier: 'ALL' | 'DIRECT' | 'ADJACENT' | 'PUBLIC_INTERNSHIP') => void;
  tierCounts?: {
    ALL: number;
    DIRECT: number;
    ADJACENT: number;
    PUBLIC_INTERNSHIP: number;
  };
  statusCounts?: {
    ALL: number;
    STAGED: number;
    AUDITED: number;
  };
  page?: number;
  totalPages?: number;
  totalJobs?: number;
  onPageChange?: (page: number) => void;
  scrapeStats: { total: number; staged: number; filteredOut: number } | null;
  scrapeTaskInfo?: { status: string; progressPct: number; errorMessage?: string | null } | null;
  sourceHealth?: ScraperSourceHealthItem[];
  preparedEmailPkg: PreparedEmailPkg | null;
  onDismissEmailPkg: () => void;
  draftingJobId: number | null;
  onRunScrapers: () => void;
  onUploadClick: () => void;
  onSelectJob: (job: DbJobPosting) => void;
  onDraftInGmail: (job: DbJobPosting) => void;
  searchQuery?: string;
  onSearchQueryChange?: (q: string) => void;
  remoteTypeFilter?: string;
  onRemoteTypeFilterChange?: (mode: string) => void;
  onlySavedFilter?: boolean;
  onOnlySavedFilterChange?: (val: boolean) => void;
  reviewOnly?: boolean;
  onReviewChange?: (enabled: boolean) => void;
  b2bOnlyFilter?: boolean;
  onB2bOnlyFilterChange?: (val: boolean) => void;
  geoEligibleOnlyFilter?: boolean;
  onGeoEligibleOnlyFilterChange?: (val: boolean) => void;
  savedJobIds?: Set<number>;
  onToggleSaveJob?: (job: DbJobPosting) => void;
  savedSearches?: SavedSearchItem[];
  onSaveSearchAlert?: () => void;
  onApplySavedSearch?: (item: SavedSearchItem) => void;
  onDeleteSavedSearch?: (searchId: number) => void;
  notifications?: NotificationItem[];
  onMarkNotificationRead?: (notifId: number) => void;
  advancedFilters?: Partial<JobSearchParams>;
  onAdvancedFiltersChange?: (patch: Partial<JobSearchParams>) => void;
  onResetFilters?: () => void;
  isLoadingJobs?: boolean;
  jobsError?: string | null;
  onRetryJobs?: () => void;
}

function formatSalaryDisplay(job: DbJobPosting): string | null {
  const hasMin = job.salary_min != null && job.salary_min > 0;
  const hasMax = job.salary_max != null && job.salary_max > 0;
  if (!hasMin && !hasMax) return null;
  const curRaw = (job.salary_currency || 'USD').trim();
  const curUpper = curRaw.toUpperCase();
  const isGel =
    curUpper === 'GEL' ||
    curRaw === '₾' ||
    curRaw.toLowerCase() === 'ლარი' ||
    curRaw === 'ᲚᲐᲠᲘ';
  const sym = isGel ? '₾' : curUpper === 'EUR' ? '€' : curUpper === 'GBP' ? '£' : '$';
  const labelCur = isGel ? 'GEL' : curUpper;
  if (hasMin && hasMax) {
    if (job.salary_min === job.salary_max) {
      return `${job.salary_max!.toLocaleString()} ${sym} (${labelCur})`;
    }
    return `${job.salary_min!.toLocaleString()}–${job.salary_max!.toLocaleString()} ${sym} (${labelCur})`;
  }
  if (hasMin) {
    return `From ${job.salary_min!.toLocaleString()} ${sym} (${labelCur})`;
  }
  return `Up to ${job.salary_max!.toLocaleString()} ${sym} (${labelCur})`;
}

function formatPostedBadge(job: DbJobPosting, lang: 'en' | 'ka' = 'en'): { label: string; isFresh: boolean } | null {
  const rawDate = job.published_at || job.posting_date || job.scraped_at;
  if (!rawDate) return null;
  const parsed = new Date(rawDate);
  const valid = !Number.isNaN(parsed.getTime());
  const ageDays = valid ? Math.floor((Date.now() - parsed.getTime()) / 86400000) : 99;
  const label = valid
    ? ageDays <= 0
      ? lang === 'ka' ? 'დღეს' : 'Today'
      : ageDays === 1
      ? lang === 'ka' ? 'გუშინ' : 'Yesterday'
      : parsed.toLocaleDateString(lang === 'ka' ? 'ka-GE' : undefined, { day: 'numeric', month: 'short', year: 'numeric' })
    : String(rawDate);
  return { label, isFresh: ageDays <= 2 };
}

export const DiscoveryFeed: React.FC<DiscoveryFeedProps> = ({
  candidateProfile,
  visibleJobs,
  profileUploaded,
  requiresProfile,
  defaultPortals = [],
  onOpenProfileVault,
  isScraping,
  selectedPortalFilter,
  onSelectPortalFilter,
  dbStatusFilter,
  onSelectStatusFilter,
  tierTab: controlledTierTab,
  onSelectTierTab,
  tierCounts,
  statusCounts,
  page = 1,
  totalPages = 1,
  totalJobs,
  onPageChange,
  scrapeStats,
  scrapeTaskInfo,
  sourceHealth = [],
  preparedEmailPkg,
  onDismissEmailPkg,
  draftingJobId,
  onRunScrapers,
  onUploadClick,
  onSelectJob,
  onDraftInGmail,
  searchQuery = '',
  onSearchQueryChange,
  remoteTypeFilter = 'ALL',
  onRemoteTypeFilterChange,
  onlySavedFilter = false,
  onOnlySavedFilterChange,
  reviewOnly, onReviewChange,
  b2bOnlyFilter = false,
  onB2bOnlyFilterChange,
  geoEligibleOnlyFilter = false,
  onGeoEligibleOnlyFilterChange,
  savedJobIds,
  onToggleSaveJob,
  savedSearches = [],
  onSaveSearchAlert,
  onApplySavedSearch,
  onDeleteSavedSearch,
  notifications = [],
  onMarkNotificationRead,
  advancedFilters,
  onAdvancedFiltersChange,
  onResetFilters,
  isLoadingJobs = false,
  jobsError = null,
  onRetryJobs,
}) => {
  const { lang, t } = useLanguage();
  const isKa = lang === 'ka';
  const [localTierTab, setLocalTierTab] = useState<'ALL' | 'DIRECT' | 'ADJACENT' | 'PUBLIC_INTERNSHIP'>('ALL');
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false);
  const activeAdvancedCount = [
    advancedFilters?.country,
    advancedFilters?.city,
    advancedFilters?.technology,
    advancedFilters?.language && advancedFilters.language !== 'ALL' ? advancedFilters.language : '',
    advancedFilters?.experience_level && advancedFilters.experience_level !== 'ALL' ? advancedFilters.experience_level : '',
    advancedFilters?.employment_type && advancedFilters.employment_type !== 'ALL' ? advancedFilters.employment_type : '',
    advancedFilters?.salary_min && advancedFilters.salary_min > 0 ? String(advancedFilters.salary_min) : '',
    advancedFilters?.only_new ? 'new' : '',
  ].filter(Boolean).length;
  const tierTab = controlledTierTab ?? localTierTab;
  const handleTierClick = (t: 'ALL' | 'DIRECT' | 'ADJACENT' | 'PUBLIC_INTERNSHIP') => {
    if (onSelectTierTab) onSelectTierTab(t);
    else setLocalTierTab(t);
  };

  const directJobs = visibleJobs.filter((j) => (j.match_tier || 'DIRECT') === 'DIRECT');
  const adjacentJobs = visibleJobs.filter((j) => j.match_tier === 'ADJACENT');
  const publicJobs = visibleJobs.filter(
    (j) => j.match_tier === 'PUBLIC_INTERNSHIP' || j.portal === 'hr.gov.ge'
  );

  const filteredDbJobs = onSelectTierTab ? visibleJobs : visibleJobs.filter((j) => {
    const tier = j.match_tier || (j.portal === 'hr.gov.ge' ? 'PUBLIC_INTERNSHIP' : 'DIRECT');
    const matchesTier = tierTab === 'ALL' || tier === tierTab;
    const matchStatus = dbStatusFilter === 'ALL' || j.status === dbStatusFilter;
    const matchPortal = selectedPortalFilter === 'ALL' || j.portal === selectedPortalFilter;
    return matchesTier && matchStatus && matchPortal;
  });

  const expVal = candidateProfile?.experience_years ?? null;
  const levelLabel =
    candidateProfile?.target_seniority_label ||
    (expVal == null || expVal <= 0.5
      ? 'Entry-Level / Intern'
      : expVal <= 2.5
      ? `Junior (${expVal} yrs)`
      : expVal <= 5
      ? `Mid-Level (${expVal} yrs)`
      : `Senior (${expVal} yrs)`);
  const primaryRole = candidateProfile?.primary_role || candidateProfile?.headline || 'Upload skills.md';
  const detectedIndustry = candidateProfile?.detected_industry || candidateProfile?.target_industry || 'Domain-Agnostic';
  const adjacentRoles = candidateProfile?.adjacent_roles || [];
  const eduList = candidateProfile?.education || [];

  const [showPortalHealth, setShowPortalHealth] = useState(false);
  const [addedPlanSkills, setAddedPlanSkills] = useState<Set<string>>(new Set());
  const [planToast, setPlanToast] = useState<string | null>(null);
  const [expandedExplainId, setExpandedExplainId] = useState<number | null>(null);

  // Saved-Search Digest Alerts (Email / Telegram Bot) UI State
  const [showDigestPanel, setShowDigestPanel] = useState(false);
  const [digestChannels, setDigestChannels] = useState<{ in_app: boolean; email: boolean; telegram: boolean }>({
    in_app: true,
    email: true,
    telegram: true,
  });
  const [digestIncludeAll, setDigestIncludeAll] = useState<boolean>(true);
  const [telegramChatId, setTelegramChatId] = useState('');
  const [digestMinScore, setDigestMinScore] = useState<number>(55);
  const [digestLanguage, setDigestLanguage] = useState<'en' | 'ka'>(lang);
  const [digestSavingSettings, setDigestSavingSettings] = useState(false);
  const [digestSavedToast, setDigestSavedToast] = useState<string | null>(null);
  const [digestBusy, setDigestBusy] = useState(false);
  const [digestError, setDigestError] = useState<string | null>(null);
  const [receipts, setReceipts] = useState<{date: string; channel: string; state: string}[]>([]);
  const [receiptError, setReceiptError] = useState(false);
  const [receiptRevision, setReceiptRevision] = useState(0);
  useEffect(() => {
    if (!showDigestPanel) return;
    let active = true;
    setReceiptError(false);
    apiJson<{deliveries: typeof receipts}>('/saved-searches/digest-schedule')
      .then(data => { if (active) setReceipts(data.deliveries || []); })
      .catch(() => { if (active) setReceiptError(true); });
    return () => { active = false; };
  }, [showDigestPanel, receiptRevision]);

  const [digestResult, setDigestResult] = useState<{
    status: string;
    digest: {
      digest_date?: string;
      searches_evaluated: number;
      total_matches: number;
      previously_sent_skipped?: number;
      groups: unknown[];
      yesterday_reminders?: unknown[];
    };
    preview_text?: string;
    delivery: Record<string, any>;
  } | null>(null);

  useEffect(() => {
    if (!showDigestPanel) return;
    let active = true;
    fetchDigestSettings()
      .then((s) => {
        if (!active) return;
        const chSet = new Set(s.channels || ['in_app', 'email', 'telegram']);
        setDigestChannels({
          in_app: chSet.has('in_app'),
          email: chSet.has('email'),
          telegram: chSet.has('telegram'),
        });
        if (typeof s.min_score === 'number') setDigestMinScore(s.min_score);
        if (s.language === 'ka' || s.language === 'en') setDigestLanguage(s.language);
        setTelegramChatId(s.telegram_chat_id || '');
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [showDigestPanel]);

  const handleSaveDigestSettings = async () => {
    const selectedChannels: string[] = [];
    if (digestChannels.in_app) selectedChannels.push('in_app');
    if (digestChannels.email) selectedChannels.push('email');
    if (digestChannels.telegram) selectedChannels.push('telegram');
    setDigestSavingSettings(true);
    setDigestError(null);
    setDigestSavedToast(null);
    try {
      await updateDigestSettings({
        channels: selectedChannels,
        min_score: digestMinScore,
        language: digestLanguage,
        telegram_chat_id: telegramChatId.trim() || null,
      });
      setDigestSavedToast(
        isKa
          ? 'ყოველდღიური დაიჯესტის პარამეტრები შენახულია (ავტომატური გაგზავნა 09:00-ზე).'
          : 'Daily digest preferences saved to your profile (auto-runs daily at 09:00).'
      );
      setTimeout(() => setDigestSavedToast(null), 4000);
    } catch (err: any) {
      setDigestError(err?.message || (isKa ? 'პარამეტრების შენახვა ვერ მოხერხდა.' : 'Could not save digest settings.'));
    } finally {
      setDigestSavingSettings(false);
    }
  };

  const handleAddSkillToPlan = async (e: React.MouseEvent, skill: string, targetRole: string) => {
    e.stopPropagation();
    const key = skill.toLowerCase();
    if (addedPlanSkills.has(key)) return;
    try {
      await addSkillToActionPlan(skill, targetRole);
      setAddedPlanSkills((prev) => new Set(prev).add(key));
      setPlanToast(`Added "${skill}" to your 7-day Skill Action Plan.`);
    } catch (err) {
      console.warn('Could not add skill to action plan:', err);
      setPlanToast(`Could not add "${skill}" — sign in and retry.`);
    }
  };

  const handleRunDigest = async (dryRun: boolean, overrideChannels?: string[]) => {
    const selectedChannels: string[] = [];
    if (overrideChannels && overrideChannels.length > 0) {
      selectedChannels.push(...overrideChannels);
    } else {
      if (digestChannels.in_app) selectedChannels.push('in_app');
      if (digestChannels.email) selectedChannels.push('email');
      if (digestChannels.telegram) selectedChannels.push('telegram');
    }
    if (selectedChannels.length === 0) {
      setDigestError('Select at least one delivery channel (In-App, Email, or Telegram).');
      return;
    }
    setDigestBusy(true);
    setDigestError(null);
    try {
      const res = await triggerSavedSearchDigest({
        channels: selectedChannels,
        telegram_chat_id: telegramChatId.trim() || undefined,
        min_score: digestMinScore,
        include_all_vacancies: digestIncludeAll,
        language: digestLanguage,
        dry_run: dryRun,
      });
      setDigestResult(res);
    } catch (err: any) {
      setDigestError(err?.message || 'Could not generate saved-search digest.');
    } finally {
      setDigestBusy(false);
    }
  };

  const formatGateLabel = (gate: string): string => {
    const g = gate.replace(/_gate$/i, '').replace(/_/g, ' ');
    return g.charAt(0).toUpperCase() + g.slice(1);
  };

  const FALLBACK_ALL_PORTALS = [
    'jobs.ge',
    'hr.ge',
    'hr.gov.ge',
    'headhunter.ge',
    'studentjob.ge',
    'jobs.ss.ge',
    'myjobs.ge',
    'ge_direct_careers',
    'remotive.com',
    'himalayas.app',
    'remoteok.com',
    'weworkremotely.com',
    'wellfound.com',
    'djinni.co',
    'dou.ua',
    'justjoin.it',
    'greenhouse.io',
    'lever.co',
    'ashbyhq.com',
    'workable.com',
    'smartrecruiters.com',
    'recruitee.com',
    'bamboohr.com',
  ];

  const GEORGIAN_PORTAL_SET = new Set([
    'jobs.ge',
    'hr.ge',
    'hr.gov.ge',
    'headhunter.ge',
    'studentjob.ge',
    'jobs.ss.ge',
    'myjobs.ge',
    'ge_direct_careers',
  ]);
  const ATS_PORTAL_SET = new Set([
    'greenhouse.io',
    'lever.co',
    'ashbyhq.com',
    'workable.com',
    'smartrecruiters.com',
    'recruitee.com',
    'bamboohr.com',
  ]);

  const discoveredPortalList = Array.from(
    new Set([
      ...defaultPortals,
      ...sourceHealth.map((s) => s.portal),
      ...(defaultPortals.length === 0 && sourceHealth.length === 0 ? FALLBACK_ALL_PORTALS : []),
    ])
  ).filter(Boolean);

  const portalGroups = [
    {
      id: 'georgian' as const,
      label: isKa ? 'საქართველო და სტუდენტური' : 'Georgian Local & Graduate',
      items: discoveredPortalList.filter((p) => GEORGIAN_PORTAL_SET.has(p)),
    },
    {
      id: 'remote' as const,
      label: isKa ? 'საერთაშორისო დისტანციური' : 'International Remote',
      items: discoveredPortalList.filter((p) => !GEORGIAN_PORTAL_SET.has(p) && !ATS_PORTAL_SET.has(p)),
    },
    {
      id: 'ats' as const,
      label: isKa ? 'გლობალური ATS პორტალები' : 'Global ATS Boards',
      items: discoveredPortalList.filter((p) => ATS_PORTAL_SET.has(p)),
    },
  ].filter((g) => g.items.length > 0);

  const [portalGroupTab, setPortalGroupTab] = useState<'all' | 'georgian' | 'remote' | 'ats'>('all');
  const activeGroupPortals =
    portalGroupTab === 'all'
      ? discoveredPortalList
      : portalGroups.find((g) => g.id === portalGroupTab)?.items || discoveredPortalList;
  const needsProfileOnboarding = Boolean(requiresProfile) || !profileUploaded;

  return (
    <div className="bg-slate-900 border border-slate-800 p-5 rounded-2xl space-y-4">
      {/* Dynamic Domain-Agnostic Role Header */}
      {profileUploaded && (
        <div className="p-3.5 rounded-xl bg-slate-950/90 border border-emerald-500/30 flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1 font-bold text-emerald-300">
                <Compass className="w-3.5 h-3.5" />
                Candidate:
              </span>
              <span className="font-bold text-white">{primaryRole}</span>
              <span className="text-slate-600">|</span>
              <span className="text-slate-400">
                Industry: <strong className="text-emerald-300">{detectedIndustry}</strong>
              </span>
              <span className="text-slate-600">|</span>
              <span className="text-slate-400">
                Target level: <strong className="text-amber-300">{levelLabel}</strong>
              </span>
            </div>
            {adjacentRoles.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                <span className="font-semibold text-indigo-300">Optimal Adjacent Paths:</span>
                {adjacentRoles.slice(0, 4).map((r) => (
                  <span
                    key={r}
                    className="px-2 py-0.5 rounded-md bg-indigo-950/60 border border-indigo-700/50 text-indigo-200"
                  >
                    {r}
                  </span>
                ))}
              </div>
            )}
            {eduList.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                <span className="font-semibold text-cyan-300">Education &amp; Internships:</span>
                {eduList.slice(0, 2).map((e, i) => (
                  <span
                    key={i}
                    className="px-2 py-0.5 rounded-md bg-cyan-950/60 border border-cyan-800/50 text-cyan-200"
                  >
                    {e.degree || e.field_of_study}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Header + Scan CTA */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-white flex items-center gap-2">
            <Database className="w-4 h-4 text-emerald-400" />
            {isKa ? 'შესაბამისი ვაკანსიების ერთიანი კატალოგი' : 'Universal Multi-Tier Optimal Opportunity Feed'}
          </h3>
          <p className="text-xs text-slate-300">
            {isKa ? (
              <>
                ავტომატურად ერგება თქვენს <code>skills.md</code> პროფილს ქართულ (<strong>Jobs.ge</strong>, <strong>HR.ge</strong>, <strong>HeadHunter.ge</strong>, <strong>HR.gov.ge</strong>) და საერთაშორისო დისტანციურ (<strong>Remotive</strong>, <strong>Himalayas</strong>, <strong>RemoteOK</strong>, <strong>Djinni</strong>, <strong>JustJoin</strong>) პორტალებზე.
              </>
            ) : (
              <>
                Adapts dynamically to your <code>skills.md</code> across Georgian portals (<strong>Jobs.ge</strong>, <strong>HR.ge</strong>, <strong>HeadHunter.ge</strong>, <strong>HR.gov.ge</strong>) and global Remote B2B boards (<strong>Remotive</strong>, <strong>Himalayas</strong>, <strong>RemoteOK</strong>, <strong>Djinni</strong>, <strong>JustJoin</strong>).
              </>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onUploadClick}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-700/20 hover:bg-emerald-700/30 border border-emerald-500/40 text-emerald-300 text-xs font-bold transition-all"
            title="Upload or replace your CV (.pdf, .docx, .md, .txt)"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>
              {profileUploaded
                ? isKa ? 'CV / პროფილის განახლება' : 'Update CV / skills.md'
                : isKa ? 'CV / skills.md ატვირთვა' : 'Upload CV / skills.md'}
            </span>
          </button>

          <button
            type="button"
            onClick={onRunScrapers}
            disabled={isScraping}
            className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-gradient-to-r from-emerald-700 to-teal-700 hover:from-emerald-700 hover:to-teal-500 text-white text-xs font-bold shadow-md shadow-emerald-600/20 transition-all disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isScraping ? 'animate-spin' : ''}`} />
            <span>
              {isScraping
                ? isKa ? 'ვაკანსიების სკანირება...' : 'Scanning Live Portals...'
                : isKa ? 'ვაკანსიების სკანირება' : 'Run Live Role Scrapers'}
            </span>
          </button>

          {['ALL', 'STAGED', 'AUDITED'].map((st) => (
            <button
              key={st}
              onClick={() => onSelectStatusFilter(st)}
              className={`text-[11px] px-2.5 py-1.5 rounded-lg font-semibold transition-colors ${
                dbStatusFilter === st
                  ? 'bg-emerald-700 text-white'
                  : 'bg-slate-950 text-slate-400 hover:text-white border border-slate-800'
              }`}
            >
              {st === 'ALL'
                ? `All Suitable (${statusCounts?.ALL ?? totalJobs ?? visibleJobs.length})`
                : st === 'STAGED'
                ? `Ready >=75% (${statusCounts?.STAGED ?? visibleJobs.filter(j => j.status === 'STAGED').length})`
                : `Match 60-74% (${statusCounts?.AUDITED ?? visibleJobs.filter(j => j.status === 'AUDITED').length})`}
            </button>
          ))}
        </div>
      </div>

      {/* Multi-Tier Tabs (Direct Matches / Adjacent Roles / Public Sector & Internships) */}
      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-800/60">
        {([
          { id: 'ALL' as const, label: `All Tiers (${tierCounts?.ALL ?? totalJobs ?? visibleJobs.length})`, active: 'bg-slate-800 text-white border border-slate-600' },
          { id: 'DIRECT' as const, label: `🎯 Direct Matches (${tierCounts?.DIRECT ?? directJobs.length})`, active: 'bg-emerald-700 text-white shadow-sm shadow-emerald-600/20', Icon: Target },
          { id: 'ADJACENT' as const, label: `🚀 Optimal Adjacent Roles (${tierCounts?.ADJACENT ?? adjacentJobs.length})`, active: 'bg-indigo-600 text-white shadow-sm shadow-indigo-600/20', Icon: Sparkles },
          { id: 'PUBLIC_INTERNSHIP' as const, label: `🏛️ Public Sector (${tierCounts?.PUBLIC_INTERNSHIP ?? publicJobs.length})`, active: 'bg-cyan-700 text-white shadow-sm shadow-cyan-600/20', Icon: Landmark },
        ]).map(({ id, label, active, Icon }) => (
          <button
            key={id}
            onClick={() => handleTierClick(id)}
            className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-xl font-bold transition-all ${
              tierTab === id ? active : 'bg-slate-950 text-slate-300 hover:text-white border border-slate-800'
            }`}
          >
            {Icon && <Icon className="w-3.5 h-3.5" />}
            <span>{label}</span>
          </button>
        ))}
      </div>

      {/* Portal Filter Chips + Search & Work Mode Bar */}
      <div className="space-y-2.5 pt-2 border-t border-slate-800/60">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-2.5">
          {/* Live Keyword Search Input */}
          {onSearchQueryChange && (
            <div className="relative flex-1 max-w-md">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" aria-hidden="true" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => onSearchQueryChange(e.target.value)}
                aria-label="Search vacancies by role, company, or skill"
                placeholder="Search by role, company, or skills (e.g. Analyst, Python, IFRS, Remote)..."
                className="w-full pl-8 pr-8 py-1.5 rounded-xl bg-slate-950 border border-slate-700 focus:border-emerald-400 focus:outline-none text-xs text-white placeholder-slate-400"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => onSearchQueryChange('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
                  aria-label="Clear search"
                  title="Clear search"
                >
                  <X className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              )}
            </div>
          )}

          {/* Work Mode, Georgia/B2B Eligibility & Saved Jobs Filter Pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            {onRemoteTypeFilterChange && (
              <>
                <span className="text-[10px] font-bold uppercase text-slate-300 mr-1 inline-flex items-center gap-1">
                  <Globe className="w-3 h-3" aria-hidden="true" /> Mode:
                </span>
                {[
                  { id: 'ALL', label: 'All Modes' },
                  { id: 'REMOTE', label: 'Remote' },
                  { id: 'HYBRID', label: 'Hybrid' },
                  { id: 'ONSITE', label: 'On-Site' },
                ].map((mode) => (
                  <button
                    key={mode.id}
                    type="button"
                    aria-pressed={remoteTypeFilter === mode.id}
                    onClick={() => onRemoteTypeFilterChange(mode.id)}
                    className={`text-[11px] px-2.5 py-1 rounded-lg font-medium transition-colors ${
                      remoteTypeFilter === mode.id
                        ? 'bg-emerald-700 text-white'
                        : 'bg-slate-950 text-slate-300 hover:text-white border border-slate-800'
                    }`}
                  >
                    {mode.label}
                  </button>
                ))}
              </>
            )}

            {onReviewChange && (
              <button type="button" aria-pressed={reviewOnly} onClick={() => onReviewChange(!reviewOnly)}
                className="text-xs rounded-lg border border-amber-600 px-3 py-1 text-amber-200 aria-pressed:bg-amber-900">
                {isKa ? 'გადასამოწმებელია' : 'Needs review'}
              </button>
            )}
            {onB2bOnlyFilterChange && (
              <button
                type="button"
                aria-pressed={b2bOnlyFilter}
                onClick={() => onB2bOnlyFilterChange(!b2bOnlyFilter)}
                className={`inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg font-semibold transition-colors ${
                  b2bOnlyFilter
                    ? 'bg-teal-600/30 border border-teal-400/70 text-teal-200'
                    : 'bg-slate-950 text-slate-300 hover:text-teal-200 border border-slate-800'
                }`}
              >
                <span>{isKa ? 'B2B დისტანციური კონტრაქტები' : 'B2B Remote Contracts'}</span>
              </button>
            )}

            {onGeoEligibleOnlyFilterChange && (
              <button
                type="button"
                aria-pressed={geoEligibleOnlyFilter}
                onClick={() => onGeoEligibleOnlyFilterChange(!geoEligibleOnlyFilter)}
                className={`inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg font-semibold transition-colors ${
                  geoEligibleOnlyFilter
                    ? 'bg-emerald-700/30 border border-emerald-400/70 text-emerald-200'
                    : 'bg-slate-950 text-slate-300 hover:text-emerald-200 border border-slate-800'
                }`}
              >
                <span>{isKa ? 'საქართველოდან ხელმისაწვდომი' : 'Georgia Eligible'}</span>
              </button>
            )}

            {onOnlySavedFilterChange && (
              <button
                type="button"
                aria-pressed={onlySavedFilter}
                onClick={() => onOnlySavedFilterChange(!onlySavedFilter)}
                className={`inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg font-semibold transition-colors ${
                  onlySavedFilter
                    ? 'bg-amber-500/20 border border-amber-400/70 text-amber-200'
                    : 'bg-slate-950 text-slate-300 hover:text-amber-200 border border-slate-800'
                }`}
              >
                <Star className={`w-3 h-3 ${onlySavedFilter ? 'fill-amber-400 text-amber-400' : ''}`} aria-hidden="true" />
                <span>{isKa ? 'შენახული' : 'Saved'} ({savedJobIds ? savedJobIds.size : 0})</span>
              </button>
            )}

            {onSaveSearchAlert && (
              <button
                type="button"
                onClick={onSaveSearchAlert}
                className="inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg font-semibold bg-slate-950 text-emerald-300 hover:text-white border border-emerald-700/60 transition-colors"
                title={isKa ? 'მიმდინარე ფილტრის შენახვა შეტყობინებად' : 'Save current filter & keywords as a vacancy alert'}
              >
                <Bookmark className="w-3 h-3" aria-hidden="true" />
                <span>{isKa ? 'ფილტრის შენახვა' : 'Save Alert Filter'}</span>
              </button>
            )}

            <button
              type="button"
              aria-expanded={showDigestPanel}
              onClick={() => setShowDigestPanel((v) => !v)}
              className={`inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg font-semibold border transition-colors ${
                showDigestPanel
                  ? 'bg-sky-900/60 border-sky-400/70 text-sky-100'
                  : 'bg-slate-950 text-sky-300 hover:text-white border-sky-700/60'
              }`}
              title={t('discovery.digestTitle')}
            >
              <Send className="w-3 h-3" aria-hidden="true" />
              <span>{t('discovery.digestBtn')}</span>
            </button>

            {onAdvancedFiltersChange && (
              <>
                <span className="text-[10px] font-bold uppercase text-slate-300 ml-1 mr-0.5">
                  {isKa ? 'დონე:' : 'Level:'}
                </span>
                {[
                  { id: 'ALL', label: isKa ? 'ყველა' : 'All Levels' },
                  { id: 'junior', label: isKa ? 'ჯუნიორი' : 'Junior' },
                  { id: 'middle', label: isKa ? 'მიდლი (Middle)' : 'Middle' },
                  { id: 'junior_mid', label: isKa ? 'ჯუნიორი + მიდლი' : 'Junior + Middle' },
                  { id: 'intern', label: isKa ? 'სტაჟიორი' : 'Intern' },
                  { id: 'senior', label: isKa ? 'სენიორი' : 'Senior' },
                  { id: 'lead', label: isKa ? 'ლიდი / ხელმძღვანელი+' : 'Lead / Principal+' },
                ].map((lvl) => {
                  const currentLvl = (advancedFilters?.experience_level || 'ALL').toLowerCase();
                  const isActive =
                    (lvl.id === 'ALL' && (!advancedFilters?.experience_level || currentLvl === 'all')) ||
                    currentLvl === lvl.id ||
                    (lvl.id === 'middle' && currentLvl === 'mid');
                  return (
                    <button
                      key={lvl.id}
                      type="button"
                      aria-pressed={isActive}
                      onClick={() =>
                        onAdvancedFiltersChange({
                          experience_level: lvl.id === 'ALL' ? undefined : lvl.id,
                        })
                      }
                      className={`text-[11px] px-2.5 py-1 rounded-lg font-medium transition-colors ${
                        isActive
                          ? 'bg-indigo-600 text-white'
                          : 'bg-slate-950 text-slate-300 hover:text-white border border-slate-800'
                      }`}
                    >
                      {lvl.label}
                    </button>
                  );
                })}
                <span
                  className="inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-1 rounded-lg bg-emerald-950/60 border border-emerald-800/70 text-emerald-300"
                  title={
                    isKa
                      ? 'ავტომატურად იმალება Ghost ვაკანსიები და 30 დღეზე მეტი ხნის განცხადებები (სავარაუდოდ უკვე დაქირავებულია).'
                      : 'Automatically excludes ghosted listings and jobs active for more than 30 days (likely already hired).'
                  }
                >
                  <ShieldCheck className="w-3 h-3" aria-hidden="true" />
                  <span>{isKa ? 'აქტიური ≤30 დღე · Ghost დამალულია' : 'Active ≤30d · Ghost Hidden'}</span>
                </span>
                <select
                  aria-label="Filter by posted date"
                  value={advancedFilters?.posted_within_days ? String(advancedFilters.posted_within_days) : ''}
                  onChange={(e) =>
                    onAdvancedFiltersChange({
                      posted_within_days: e.target.value ? Number(e.target.value) : undefined,
                    })
                  }
                  className="text-[11px] px-2.5 py-1 rounded-lg bg-slate-950 text-slate-200 border border-slate-700 focus:border-emerald-400 focus:outline-none"
                >
                  <option value="">{isKa ? 'თარიღი: ≤ 30 დღე (ნაგულისხმევი)' : 'Date: Active ≤ 30 Days'}</option>
                  <option value="1">{isKa ? 'ბოლო 24 სთ' : 'Last 24h'}</option>
                  <option value="3">{isKa ? 'ბოლო 3 დღე' : 'Last 3 Days'}</option>
                  <option value="7">{isKa ? 'ბოლო 7 დღე' : 'Last 7 Days'}</option>
                  <option value="14">{isKa ? 'ბოლო 14 დღე' : 'Last 14 Days'}</option>
                  <option value="30">{isKa ? 'ბოლო 30 დღე' : 'Last 30 Days'}</option>
                </select>
                <select
                  aria-label="Sort vacancies"
                  value={advancedFilters?.sort_by || 'newest'}
                  onChange={(e) => onAdvancedFiltersChange({ sort_by: e.target.value })}
                  className="text-[11px] px-2.5 py-1 rounded-lg bg-slate-950 text-slate-200 border border-slate-700 focus:border-emerald-400 focus:outline-none"
                >
                  <option value="newest">{t('discovery.sortNewest')}</option>
                  <option value="relevance">{t('discovery.sortMatch')}</option>
                  <option value="deadline_soon">{t('discovery.sortDeadline')}</option>
                  <option value="salary_desc">{t('discovery.sortSalary')}</option>
                  <option value="company_asc">{t('discovery.sortCompany')}</option>
                </select>
                <button
                  type="button"
                  aria-expanded={showAdvancedFilters}
                  onClick={() => setShowAdvancedFilters((v) => !v)}
                  className={`inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg font-semibold border transition-colors ${
                    showAdvancedFilters || activeAdvancedCount > 0
                      ? 'bg-indigo-950/60 border-indigo-500/70 text-indigo-200'
                      : 'bg-slate-950 text-slate-300 hover:text-white border-slate-800'
                  }`}
                >
                  <SlidersHorizontal className="w-3 h-3" aria-hidden="true" />
                  <span>{isKa ? 'ფილტრები' : 'Filters'}{activeAdvancedCount > 0 ? ` (${activeAdvancedCount})` : ''}</span>
                </button>
              </>
            )}
          </div>
        </div>

        {onAdvancedFiltersChange && showAdvancedFilters && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 p-3 rounded-xl bg-slate-950/85 border border-slate-800 text-xs">
            {([
              { key: 'country' as const, label: 'Filter by country', placeholder: isKa ? 'ქვეყანა (მაგ. საქართველო, გერმანია)' : 'Country (e.g. Georgia, Germany)' },
              { key: 'city' as const, label: 'Filter by city', placeholder: isKa ? 'ქალაქი (მაგ. თბილისი, ბერლინი)' : 'City (e.g. Tbilisi, Berlin)' },
              { key: 'technology' as const, label: 'Filter by skill or technology', placeholder: isKa ? 'უნარები / ხელსაწყოები (მაგ. SQL, Excel, Python)' : 'Skills / Tools (e.g. SQL, Excel, Python)' },
            ]).map((f) => (
              <input
                key={f.key}
                type="text"
                aria-label={f.label}
                value={advancedFilters?.[f.key] || ''}
                onChange={(e) => onAdvancedFiltersChange({ [f.key]: e.target.value })}
                placeholder={f.placeholder}
                className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 placeholder-slate-400 focus:outline-none focus:border-emerald-400"
              />
            ))}
            <input
              type="number"
              min={0}
              step={200}
              aria-label="Minimum monthly salary"
              value={advancedFilters?.salary_min || ''}
              onChange={(e) => onAdvancedFiltersChange({ salary_min: e.target.value ? Number(e.target.value) : undefined })}
              placeholder={isKa ? 'მინ. ხელფასი (მაგ. 2000)' : 'Min Salary (e.g. 2000)'}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 placeholder-slate-400 focus:outline-none focus:border-emerald-400"
            />
            {([
              {
                key: 'language' as const,
                label: 'Filter by language',
                options: [
                  ['ALL', isKa ? 'ნებისმიერი ენა' : 'Any Language'],
                  ['English', isKa ? 'ინგლისური' : 'English'],
                  ['Georgian', 'Georgian / ქართული'],
                  ['German', isKa ? 'გერმანული' : 'German'],
                ],
              },
              {
                key: 'experience_level' as const,
                label: 'Filter by experience level',
                options: [
                  ['ALL', isKa ? 'ნებისმიერი დონე' : 'Any Experience Level'],
                  ['intern', isKa ? 'სტაჟიორი' : 'Intern / Trainee'],
                  ['junior', isKa ? 'ჯუნიორი / დამწყები' : 'Junior / Entry'],
                  ['middle', isKa ? 'მიდლი (Middle)' : 'Middle (Mid-Level)'],
                  ['junior_mid', isKa ? 'ჯუნიორი + მიდლი' : 'Junior + Middle'],
                  ['senior', isKa ? 'უფროსი (Senior)' : 'Senior'],
                  ['lead', isKa ? 'ლიდი / Principal / დირექტორი+' : 'Lead / Principal / Head / Director+'],
                ],
              },
              {
                key: 'employment_type' as const,
                label: 'Filter by employment type',
                options: [
                  ['ALL', isKa ? 'ნებისმიერი განაკვეთი' : 'Any Employment Type'],
                  ['full_time', isKa ? 'სრული განაკვეთი' : 'Full-Time'],
                  ['part_time', isKa ? 'ნახევარი განაკვეთი' : 'Part-Time'],
                  ['contract', isKa ? 'კონტრაქტი / B2B' : 'Contract / B2B'],
                  ['internship', isKa ? 'სტაჟირება' : 'Internship'],
                ],
              },
            ]).map((s) => (
              <select
                key={s.key}
                aria-label={s.label}
                value={advancedFilters?.[s.key] || 'ALL'}
                onChange={(e) => onAdvancedFiltersChange({ [s.key]: e.target.value === 'ALL' ? undefined : e.target.value })}
                className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 focus:outline-none focus:border-emerald-400"
              >
                {s.options.map(([v, txt]) => <option key={v} value={v}>{txt}</option>)}
              </select>
            ))}
            <div className="flex items-center justify-between gap-2">
              <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(advancedFilters?.only_new)}
                  onChange={(e) => onAdvancedFiltersChange({ only_new: e.target.checked })}
                  className="rounded border-slate-600 bg-slate-900 text-emerald-500"
                />
                <span>{isKa ? 'მხოლოდ გაუგზავნელი' : 'Only Unapplied'}</span>
              </label>
              {onResetFilters && (
                <button type="button" onClick={onResetFilters} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] font-semibold">
                  {isKa ? 'გასუფთავება' : 'Clear All'}
                </button>
              )}
            </div>
          </div>
        )}

        {/* Saved-Search Digest Alerts (Email / Telegram Bot) Panel */}
        {showDigestPanel && (
          <div className="p-3.5 rounded-xl bg-slate-950/90 border border-sky-700/60 space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Send className="w-4 h-4 text-sky-400" aria-hidden="true" />
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-bold text-white">
                      {isKa ? 'ყოველდღიური ვაკანსიების დაიჯესტი (ელფოსტა და Telegram)' : 'Daily Job Digest Alerts (Email & Telegram Bot)'}
                    </span>
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-950/70 border border-emerald-700/60 text-emerald-300">
                      {isKa ? 'ავტომატურად იგზავნება 09:00-ზე (Asia/Tbilisi)' : 'Auto-sends daily at 09:00 AM (Asia/Tbilisi)'}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {isKa
                      ? 'გიგზავნით ახალ ვაკანსიებს (პირდაპირი, მომიჯნავე და საჯარო სექტორი) თავსებადობის %, ხარვეზების და დაკლებული უნარების მითითებით.'
                      : 'Sends all NEW vacancies (Direct, Adjacent & Public Sector) with Match %, Mismatch/Gap %, and exact missing skills. Previously sent jobs are never resent (only a short yesterday reminder).'}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowDigestPanel(false)}
                className="text-slate-400 hover:text-white p-1"
                aria-label="Close digest alerts panel"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {!digestIncludeAll && savedSearches.length === 0 && onSaveSearchAlert && (
              <div className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg bg-amber-950/40 border border-amber-700/50 text-[11px] text-amber-200">
                <span>
                  {isKa
                    ? 'შენახული ფილტრები ჯერ არ გაქვთ. მონიშნეთ „ყველა ვაკანსია“ ან შეინახეთ მიმდინარე ფილტრი.'
                    : 'No Saved Search alerts yet. Switch to “All Vacancies” or save your current filters first.'}
                </span>
                <button
                  type="button"
                  onClick={onSaveSearchAlert}
                  className="px-2.5 py-1 rounded-md bg-emerald-700 hover:bg-emerald-600 text-white font-semibold"
                >
                  {isKa ? '+ მიმდინარე ფილტრის შენახვა' : '+ Save Current Filters as Alert'}
                </button>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3">
              <label className="inline-flex items-center gap-1.5 text-[11px] text-emerald-200 font-semibold cursor-pointer">
                <input
                  type="checkbox"
                  checked={digestIncludeAll}
                  onChange={(e) => setDigestIncludeAll(e.target.checked)}
                  className="rounded border-slate-600 bg-slate-900 text-emerald-500"
                />
                <span>{isKa ? 'ყველა ვაკანსია (პირდაპირი + მომიჯნავე + საჯარო)' : 'All Vacancies (Direct + Adjacent + Public)'}</span>
              </label>
              <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={digestChannels.in_app}
                  onChange={(e) => setDigestChannels((c) => ({ ...c, in_app: e.target.checked }))}
                  className="rounded border-slate-600 bg-slate-900 text-sky-500"
                />
                <span>{isKa ? 'აპლიკაციაში შეტყობინება' : 'In-App Alert'}</span>
              </label>
              <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={digestChannels.email}
                  onChange={(e) => setDigestChannels((c) => ({ ...c, email: e.target.checked }))}
                  className="rounded border-slate-600 bg-slate-900 text-sky-500"
                />
                <span>{isKa ? 'ელფოსტის დაიჯესტი (Gmail)' : 'Email Digest (Gmail)'}</span>
              </label>
              <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={digestChannels.telegram}
                  onChange={(e) => setDigestChannels((c) => ({ ...c, telegram: e.target.checked }))}
                  className="rounded border-slate-600 bg-slate-900 text-sky-500"
                />
                <span>{isKa ? 'Telegram ბოტი' : 'Telegram Bot'}</span>
              </label>

              <select
                aria-label="Minimum digest match score"
                value={digestMinScore}
                onChange={(e) => setDigestMinScore(Number(e.target.value))}
                className="text-[11px] px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value={0}>{isKa ? 'მინ. ქულა: ყველა (0%+)' : 'Min Score: All (0%+)'}</option>
                <option value={50}>{isKa ? 'მინ. ქულა: 50%+' : 'Min Score: 50%+'}</option>
                <option value={55}>{isKa ? 'მინ. ქულა: 55%+' : 'Min Score: 55%+'}</option>
                <option value={65}>{isKa ? 'მინ. ქულა: 65%+' : 'Min Score: 65%+'}</option>
                <option value={75}>{isKa ? 'მინ. ქულა: 75%+' : 'Min Score: 75%+'}</option>
                <option value={85}>{isKa ? 'მინ. ქულა: 85%+' : 'Min Score: 85%+'}</option>
              </select>

              <select
                aria-label="Digest language"
                value={digestLanguage}
                onChange={(e) => setDigestLanguage(e.target.value === 'ka' ? 'ka' : 'en')}
                className="text-[11px] px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="en">EN Digest</option>
                <option value="ka">ქართული დაიჯესტი</option>
              </select>

              {digestChannels.telegram && (
                <input
                  type="text"
                  value={telegramChatId}
                  readOnly
                  placeholder={isKa ? 'დააკავშირეთ Telegram პროფილიდან' : 'Link Telegram in your profile'}
                  aria-label="Telegram Chat ID"
                  className="text-[11px] px-2.5 py-1 rounded-lg bg-slate-900 border border-sky-700/70 text-slate-100 placeholder-slate-400 w-64"
                />
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={digestSavingSettings}
                onClick={() => void handleSaveDigestSettings()}
                className="px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white text-[11px] font-semibold disabled:opacity-50"
              >
                {digestSavingSettings ? (isKa ? 'ინახება...' : 'Saving...') : t('discovery.saveSettings')}
              </button>
              <button
                type="button"
                disabled={digestBusy}
                onClick={() => void handleRunDigest(true)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 text-[11px] font-semibold disabled:opacity-50"
              >
                {digestBusy ? (isKa ? 'მზადდება...' : 'Running...') : t('discovery.previewDigest')}
              </button>
              <button
                type="button"
                disabled={digestBusy}
                onClick={() => void handleRunDigest(false, ['telegram'])}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-[11px] font-semibold disabled:opacity-50"
                title={isKa ? 'გაგზავნა მხოლოდ Telegram-ზე' : 'Send only to Telegram'}
              >
                <Send className="w-3 h-3" aria-hidden="true" />
                <span>{digestBusy ? (isKa ? 'იგზავნება...' : 'Sending...') : (isKa ? 'გაგზავნა Telegram-ზე' : 'Send to Telegram')}</span>
              </button>
              <button
                type="button"
                disabled={digestBusy}
                onClick={() => void handleRunDigest(false, ['email'])}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-semibold disabled:opacity-50"
                title={isKa ? 'გაგზავნა მხოლოდ Gmail-ზე' : 'Send only to Gmail'}
              >
                <Send className="w-3 h-3" aria-hidden="true" />
                <span>{digestBusy ? (isKa ? 'იგზავნება...' : 'Sending...') : (isKa ? 'გაგზავნა Gmail-ზე' : 'Send to Gmail')}</span>
              </button>
              <button
                type="button"
                disabled={digestBusy}
                onClick={() => void handleRunDigest(false)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-700 hover:bg-slate-600 text-white text-[11px] font-semibold disabled:opacity-50"
              >
                <Send className="w-3 h-3" aria-hidden="true" />
                <span>{digestBusy ? (isKa ? 'იგზავნება...' : 'Sending...') : t('discovery.sendDigest')}</span>
              </button>
              <span className="text-[10px] text-slate-400">
                Telegram uses <code className="text-sky-300">TELEGRAM_BOT_TOKEN</code> from <code className="text-slate-300">backend/.env</code>.
              </span>
            </div>

            {digestSavedToast && (
              <div className="text-[11px] text-emerald-300 bg-emerald-950/40 border border-emerald-800/60 px-3 py-1.5 rounded-lg">
                {digestSavedToast}
              </div>
            )}

            {digestError && (
              <div className="text-[11px] text-rose-300 bg-rose-950/40 border border-rose-800/60 px-3 py-1.5 rounded-lg">
                {digestError}
              </div>
            )}

            {receiptError && <p role="alert">{isKa ? 'ისტორია მიუწვდომელია' : 'Delivery history unavailable'}</p>}
            {receipts.length > 0 && <details className="text-xs text-slate-200">
              <summary className="cursor-pointer">{isKa ? 'გაგზავნის ისტორია' : 'Scheduled delivery history'}</summary>
              {receipts.map(r => <div key={r.date + r.channel} className="my-2 flex flex-wrap gap-3">
                {r.date} · {r.channel} · {r.state}
                {r.state === 'uncertain' && [true, false].map(received => <button key={String(received)}
                  className="underline" type="button" onClick={async () => {
                    if (!window.confirm(received ? (isKa ? 'მიღება დადასტურებულია?' : 'Confirm receipt?') :
                      (isKa ? 'დადასტურებულია, რომ არ მიგიღიათ?' : 'Have you verified non-delivery? This permits a retry.'))) return;
                    try {
                      await apiJson('/saved-searches/reconcile', {
                        method: 'POST', body: { day: r.date, channel: r.channel, received },
                      });
                      setReceiptRevision(n => n + 1);
                    } catch { setReceiptError(true); }
                  }}>{received ? (isKa ? 'მივიღე' : 'Received') : (isKa ? 'არ მიმიღია' : 'Verified not delivered')}</button>)}
              </div>)}
            </details>}
            {digestResult && (
              <div className="p-2.5 rounded-lg bg-slate-900/90 border border-slate-800 space-y-1.5 text-[11px]">
                <div className="flex flex-wrap items-center gap-2 font-semibold text-emerald-300">
                  <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>
                    Status: {digestResult.status} — {digestResult.digest.total_matches} match(es) across {digestResult.digest.searches_evaluated} saved search(es)
                  </span>
                </div>
                {Object.keys(digestResult.delivery || {}).length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(digestResult.delivery).map(([ch, info]) => (
                      <span
                        key={ch}
                        className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${
                          info?.sent
                            ? 'bg-emerald-950/70 border-emerald-700 text-emerald-300'
                            : 'bg-amber-950/60 border-amber-700/60 text-amber-200'
                        }`}
                      >
                        {ch}: {info?.sent ? 'Delivered' : info?.dry_run ? 'Preview Only' : info?.reason || info?.mode || 'Not Configured'}
                      </span>
                    ))}
                  </div>
                )}
                {digestResult.preview_text && (
                  <pre className="mt-1 p-2 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-300 whitespace-pre-wrap max-h-40 overflow-y-auto">
                    {digestResult.preview_text}
                  </pre>
                )}
              </div>
            )}
          </div>
        )}

        {planToast && (
          <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-emerald-950/40 border border-emerald-700/60 text-xs text-emerald-200">
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
              <span>{planToast}</span>
            </span>
            <button
              type="button"
              onClick={() => setPlanToast(null)}
              className="text-emerald-300 hover:text-white"
              aria-label="Dismiss skill plan notice"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {(savedSearches.length > 0 || notifications.some((n) => !n.is_read)) && (
          <div className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-xl bg-slate-950/80 border border-slate-800 text-[11px]">
            <div className="flex flex-wrap items-center gap-1.5">
              {savedSearches.length > 0 && (
                <span className="font-bold uppercase text-[10px] text-slate-300 mr-1">Saved Alerts:</span>
              )}
              {savedSearches.map((ss) => (
                <span
                  key={ss.id}
                  className="inline-flex items-center gap-1 bg-slate-900 border border-slate-700 rounded-lg pl-2 pr-1 py-0.5 text-slate-200"
                >
                  <button
                    type="button"
                    onClick={() => onApplySavedSearch?.(ss)}
                    className="hover:text-emerald-300 font-medium"
                  >
                    {ss.name}
                  </button>
                  {onDeleteSavedSearch && (
                    <button
                      type="button"
                      onClick={() => onDeleteSavedSearch(ss.id)}
                      aria-label={`Delete alert ${ss.name}`}
                      className="p-0.5 text-slate-400 hover:text-rose-400"
                    >
                      <Trash2 className="w-2.5 h-2.5" aria-hidden="true" />
                    </button>
                  )}
                </span>
              ))}
            </div>

            {notifications.filter((n) => !n.is_read).length > 0 && (
              <div className="flex items-center gap-2 flex-wrap">
                <span className="inline-flex items-center gap-1 text-amber-300 font-semibold">
                  <Bell className="w-3 h-3" aria-hidden="true" />
                  <span>{notifications.filter((n) => !n.is_read).length} New Alerts:</span>
                </span>
                {notifications
                  .filter((n) => !n.is_read)
                  .slice(0, 2)
                  .map((n) => (
                    <button
                      key={n.id}
                      type="button"
                      onClick={() => onMarkNotificationRead?.(n.id)}
                      className="px-2 py-0.5 rounded bg-amber-950/60 border border-amber-700/50 text-amber-200 hover:bg-amber-900/60 truncate max-w-[220px]"
                      title="Click to dismiss notification"
                    >
                      {n.title}
                    </button>
                  ))}
              </div>
            )}
          </div>
        )}

        {/* Grouped Dynamic Portal Filter Chips (23+ Portals) */}
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[10px] font-bold uppercase text-slate-300 mr-1">
              {isKa ? `პორტალები (${discoveredPortalList.length}):` : `Portals (${discoveredPortalList.length}):`}
            </span>
            <button
              type="button"
              onClick={() => {
                setPortalGroupTab('all');
                onSelectPortalFilter('ALL');
              }}
              aria-pressed={selectedPortalFilter === 'ALL' && portalGroupTab === 'all'}
              className={`text-[11px] px-2.5 py-1 rounded-lg font-semibold transition-colors ${
                selectedPortalFilter === 'ALL' && portalGroupTab === 'all'
                  ? 'bg-emerald-700 text-white'
                  : 'bg-slate-950 text-slate-300 hover:text-white border border-slate-800'
              }`}
            >
              {isKa ? `ყველა (${discoveredPortalList.length})` : `ALL (${discoveredPortalList.length})`}
            </button>
            {portalGroups.map((grp) => (
              <button
                key={grp.id}
                type="button"
                aria-pressed={portalGroupTab === grp.id}
                onClick={() => setPortalGroupTab(grp.id)}
                className={`text-[10px] px-2.5 py-1 rounded-lg font-semibold border transition-colors ${
                  portalGroupTab === grp.id
                    ? 'bg-indigo-700 text-white border-indigo-500'
                    : 'bg-slate-950 text-slate-300 hover:text-white border-slate-800'
                }`}
              >
                {grp.label} ({grp.items.length})
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {activeGroupPortals.map((p) => (
              <button
                key={p}
                type="button"
                aria-pressed={selectedPortalFilter === p}
                onClick={() => onSelectPortalFilter(selectedPortalFilter === p ? 'ALL' : p)}
                className={`text-[11px] px-2.5 py-1 rounded-lg font-medium transition-colors ${
                  selectedPortalFilter === p
                    ? 'bg-emerald-700 text-white'
                    : 'bg-slate-950 text-slate-300 hover:text-white border border-slate-800'
                }`}
              >
                {p}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Prepared Gmail Package Banner */}
      {preparedEmailPkg && (
        <div className="p-4 rounded-xl border text-xs space-y-2.5 bg-emerald-950/35 border-emerald-700/60">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <span className="text-[10px] font-bold uppercase block text-emerald-400">
                {preparedEmailPkg.gmail_draft_saved
                  ? `Gmail Draft created with ${preparedEmailPkg.docx_filename} ALREADY attached — open Gmail Drafts and click Send!`
                  : `CV downloaded (${preparedEmailPkg.docx_filename}) — attach it in Gmail Compose (or configure Gmail App Password for auto-attachment)`}
              </span>
              <span className="text-white font-semibold">
                {preparedEmailPkg.title} ({preparedEmailPkg.company}) &mdash; Subject:{' '}
                <code className="text-emerald-300">{preparedEmailPkg.subject}</code>
              </span>
              {preparedEmailPkg.draft_error && !preparedEmailPkg.gmail_draft_saved && (
                <p className="text-[11px] text-amber-300 mt-1">{preparedEmailPkg.draft_error}</p>
              )}
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <a
                href={`${BACKEND_ORIGIN}${preparedEmailPkg.docx_url}`}
                download={preparedEmailPkg.docx_filename}
                className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-semibold"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Word (.docx)</span>
              </a>
              <a
                href={`${BACKEND_ORIGIN}${preparedEmailPkg.pdf_url}`}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 font-semibold"
              >
                <Download className="w-3.5 h-3.5" />
                <span>PDF CV</span>
              </a>
              <a
                href={preparedEmailPkg.gmailUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-rose-700 hover:bg-rose-500 text-white font-semibold"
              >
                <Mail className="w-3.5 h-3.5" />
                <span>{preparedEmailPkg.gmail_draft_saved ? 'Open Gmail Drafts' : 'Open Gmail Compose'}</span>
              </a>
              <button
                type="button"
                onClick={onDismissEmailPkg}
                className="px-2 py-1 text-slate-400 hover:text-white"
              >
                Dismiss
              </button>
            </div>
          </div>
          <div className="bg-slate-950/80 border border-slate-800 rounded-lg p-2.5 text-[11px] text-slate-300 whitespace-pre-wrap">
            {preparedEmailPkg.cover_letter}
          </div>
        </div>
      )}

      {/* Async Background Scan Status Bar */}
      {scrapeTaskInfo && ['PENDING', 'QUEUED', 'RUNNING', 'PROCESSING', 'FAILED'].includes(scrapeTaskInfo.status) && (
        <div
          className={`text-xs px-3.5 py-2.5 rounded-xl border space-y-1.5 ${
            scrapeTaskInfo.status === 'FAILED'
              ? 'bg-rose-950/40 border-rose-800 text-rose-300'
              : 'bg-emerald-950/40 border-emerald-800/70 text-emerald-200'
          }`}
        >
          <div className="flex items-center justify-between gap-2 font-semibold">
            <span>
              {scrapeTaskInfo.status === 'FAILED'
                ? `Scan Failed: ${scrapeTaskInfo.errorMessage || 'Check portal network status'}`
                : `Portal Scan (${scrapeTaskInfo.status}) — scoring remote & local matches...`}
            </span>
            <span className="font-mono">{scrapeTaskInfo.progressPct}%</span>
          </div>
          {scrapeTaskInfo.status !== 'FAILED' && (
            <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-sky-500 to-emerald-400 transition-all duration-300"
                style={{ width: `${Math.min(100, Math.max(8, scrapeTaskInfo.progressPct))}%` }}
              />
            </div>
          )}
        </div>
      )}

      {/* Synchronized Feed Stats Banner */}
      {(Boolean(totalJobs) || visibleJobs.length > 0 || Boolean(scrapeStats)) && (
        <div className="text-xs bg-emerald-950/30 border border-emerald-800/60 text-emerald-300 px-3.5 py-2 rounded-xl flex items-center justify-between flex-wrap gap-2">
          <span>
            ✅ Found <strong>{totalJobs ?? visibleJobs.length}</strong> suitable opportunities ({tierCounts?.DIRECT ?? directJobs.length} Direct • {tierCounts?.ADJACENT ?? adjacentJobs.length} Adjacent • {tierCounts?.PUBLIC_INTERNSHIP ?? publicJobs.length} Public Sector)
            <span className="text-emerald-300 ml-1.5">(showing {visibleJobs.length} on page {page} of {totalPages})</span>
            {scrapeStats && scrapeStats.filteredOut > 0 && (
              <span className="text-slate-400 ml-1.5">
                ({Math.max(0, scrapeStats.filteredOut)} filtered out by location/seniority gates)
              </span>
            )}
          </span>
          <span className="text-emerald-400 font-bold">
            {statusCounts?.STAGED ?? visibleJobs.filter((j) => j.status === 'STAGED').length} ready to apply (&gt;= 75% match)
          </span>
        </div>
      )}

      {/* API Error Banner (never masquerade errors as zero results) */}
      {jobsError && (
        <div
          role="alert"
          className="p-4 rounded-xl bg-rose-950/40 border border-rose-800/70 text-rose-200 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3"
        >
          <div className="flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-400 flex-shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <strong className="block text-rose-100">Could not load vacancies</strong>
              <span>{jobsError}</span>
            </div>
          </div>
          {onRetryJobs && (
            <button
              type="button"
              onClick={onRetryJobs}
              className="px-3.5 py-1.5 rounded-lg bg-rose-800 hover:bg-rose-700 text-white font-semibold self-start sm:self-center"
            >
              Retry Search
            </button>
          )}
        </div>
      )}

      {/* Search Loading Indicator */}
      {isLoadingJobs && !jobsError && (
        <div className="text-xs text-emerald-300 bg-slate-950/70 border border-slate-800 px-3.5 py-2.5 rounded-xl flex items-center gap-2" aria-live="polite">
          <RefreshCw className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
          <span>Updating vacancy matches...</span>
        </div>
      )}

      {/* Empty State */}
      {!isLoadingJobs && !jobsError && (needsProfileOnboarding || filteredDbJobs.length === 0) && (
        <div className="text-xs text-slate-400 text-center py-8 px-4 border border-dashed border-slate-700 bg-slate-950/60 rounded-xl space-y-3">
          {needsProfileOnboarding ? (
            <>
              <h4 className="text-sm font-bold text-white">
                {isKa
                  ? 'ატვირთეთ თქვენი CV ან შეავსეთ პროფილი'
                  : 'Upload your CV or complete your profile to unlock personalized vacancies'}
              </h4>
              <p className="text-xs text-slate-300 max-w-lg mx-auto leading-relaxed">
                {isKa
                  ? 'ატვირთეთ თქვენი CV ან შეავსეთ პროფილი, რომ AI-მ მოიძიოს ზუსტად თქვენს პროფესიაზე მორგებული ვაკანსიები (23+ ქართული და საერთაშორისო დისტანციური პორტალიდან).'
                  : 'Upload your CV (.pdf, .docx, .md) or complete your Profile Vault so AI scans and ranks vacancies tailored strictly to your real profession across 23+ Georgian and international remote portals.'}
              </p>
              <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={onUploadClick}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-500 text-white text-xs font-bold shadow-md transition-colors"
                >
                  <Upload className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>{isKa ? 'CV-ის ატვირთვა (.pdf / .docx / .md)' : 'Upload CV Now'}</span>
                </button>
                {onOpenProfileVault && (
                  <button
                    type="button"
                    onClick={onOpenProfileVault}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-600 text-slate-100 text-xs font-bold transition-colors"
                  >
                    <Compass className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                    <span>{isKa ? 'პროფილის საცავის გახსნა' : 'Open Profile Vault'}</span>
                  </button>
                )}
              </div>
            </>
          ) : selectedPortalFilter !== 'ALL' ? (
            <div className="space-y-2 max-w-lg mx-auto">
              <h4 className="text-sm font-bold text-white">
                No active suitable vacancies currently on {selectedPortalFilter}
              </h4>
              <p className="text-xs text-slate-400 leading-relaxed">
                {selectedPortalFilter === 'dou.ua'
                  ? 'Many postings on DOU.ua require local Ukrainian or Russian language fluency. If you speak Ukrainian or Russian, add it to your skills.md to unlock Ukrainian remote roles; otherwise, explore English remote roles or switch to other portals.'
                  : selectedPortalFilter === 'headhunter.ge'
                  ? 'HeadHunter.ge postings often require Russian language. Add Russian to your skills.md to unlock them, or switch to Jobs.ge / HR.ge.'
                  : `Currently no active listings on ${selectedPortalFilter} match your experience level and location criteria.`}
              </p>
              <div className="flex items-center justify-center gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => onSelectPortalFilter('ALL')}
                  className="px-3.5 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-500 text-white font-semibold"
                >
                  View All Portals
                </button>
                <button
                  type="button"
                  onClick={onRunScrapers}
                  disabled={isScraping}
                  className="px-3.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 font-semibold"
                >
                  Re-scan Portals
                </button>
              </div>
            </div>
          ) : (
            <div className="space-y-1">
              <h4 className="text-sm font-bold text-white">No matching live vacancies in this tab</h4>
              <p className="text-xs text-slate-400">
                Try switching between Direct Matches, Optimal Adjacent Roles, or All Tiers above, or click <strong>Run Live Role Scrapers</strong>.
              </p>
            </div>
          )}
        </div>
      )}

      {/* Portal Source Health Strip (Phase 5 P0) */}
      {sourceHealth.length > 0 && (
        <div className="rounded-xl bg-slate-950/70 border border-slate-800 px-3.5 py-2.5 text-xs">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2 text-slate-300">
              <Database className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
              <span className="font-semibold">Portal Source Health ({sourceHealth.length} active sources)</span>
              {sourceHealth.some((s) => s.zero_run_alert || s.status === 'error' || s.status === 'timeout') && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-950/80 border border-amber-700/70 text-amber-300 text-[10px] font-semibold">
                  <AlertTriangle className="w-3 h-3" aria-hidden="true" />
                  <span>
                    {sourceHealth.filter((s) => s.zero_run_alert || s.status === 'error' || s.status === 'timeout').length} source alert(s)
                  </span>
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => setShowPortalHealth((prev) => !prev)}
              aria-expanded={showPortalHealth}
              className="text-[11px] font-semibold text-emerald-400 hover:text-emerald-300"
            >
              {showPortalHealth ? 'Hide source status' : 'Inspect source status'}
            </button>
          </div>
          {showPortalHealth && (
            <div className="mt-2.5 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
              {sourceHealth.map((src) => {
                const count = src.last_count ?? src.jobs_found ?? 0;
                const isErr = src.status === 'error' || src.status === 'timeout';
                const isZeroAlert = Boolean(src.zero_run_alert);
                return (
                  <div
                    key={src.portal}
                    className={`px-2.5 py-1.5 rounded-lg border text-[11px] ${
                      isErr
                        ? 'bg-rose-950/40 border-rose-800/70 text-rose-200'
                        : isZeroAlert
                        ? 'bg-amber-950/40 border-amber-800/70 text-amber-200'
                        : 'bg-slate-900 border-slate-800 text-slate-300'
                    }`}
                    title={src.last_error || `${src.portal}: ${src.status}`}
                  >
                    <div className="font-semibold truncate">{src.portal}</div>
                    <div className="text-[10px] text-slate-400">
                      {isZeroAlert ? '0 results (3+ runs)' : `${src.status} • ${count} jobs`}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Cards Grid */}
      {!needsProfileOnboarding && (
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
        {filteredDbJobs.map((job) => {
          const isStaged = job.status === 'STAGED';
          const tier = job.match_tier || (job.portal === 'hr.gov.ge' ? 'PUBLIC_INTERNSHIP' : 'DIRECT');
          const salaryStr = formatSalaryDisplay(job);
          return (
            <div
              key={`${job.portal}-${job.external_id}`}
              role="button"
              tabIndex={0}
              onClick={() => onSelectJob(job)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelectJob(job);
                }
              }}
              aria-label={`Inspect ${job.title} at ${job.company}`}
              className={`p-3.5 rounded-xl border cursor-pointer transition-all flex flex-col justify-between text-left ${
                isStaged
                  ? 'bg-slate-950 border-emerald-700/60 hover:border-emerald-400'
                  : tier === 'ADJACENT'
                  ? 'bg-slate-950 border-indigo-700/60 hover:border-indigo-400'
                  : 'bg-slate-950/70 border-slate-800 hover:border-slate-600'
              }`}
            >
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-1 flex-wrap">
                  <div className="flex items-center gap-1 flex-wrap">
                    <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-slate-900 text-emerald-300 border border-slate-700">
                      {job.portal} • {job.market}
                    </span>
                    {job.also_on_portals && job.also_on_portals.length > 0 && (
                      <span
                        className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-900 text-cyan-300 border border-cyan-800/70"
                        title={`Cross-portal duplicate clustered from: ${job.also_on_portals.join(', ')}`}
                      >
                        Also on: {job.also_on_portals.join(', ')}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1">
                    {onToggleSaveJob && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onToggleSaveJob(job);
                        }}
                        aria-label={savedJobIds?.has(job.id) ? `Unsave ${job.title}` : `Save ${job.title}`}
                        className={`p-1 rounded-md border transition-colors ${
                          savedJobIds?.has(job.id)
                            ? 'bg-amber-500/20 border-amber-500/50 text-amber-300'
                            : 'bg-slate-900 border-slate-800 text-slate-300 hover:text-amber-300'
                        }`}
                        title={savedJobIds?.has(job.id) ? 'Remove from Saved Jobs' : 'Bookmark / Save Job for later'}
                      >
                        <Star
                          className={`w-3 h-3 ${
                            savedJobIds?.has(job.id) ? 'fill-amber-400 text-amber-400' : ''
                          }`}
                          aria-hidden="true"
                        />
                      </button>
                    )}
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded ${
                        isStaged
                          ? 'bg-emerald-950 text-emerald-300 border border-emerald-800'
                          : 'bg-amber-950 text-amber-300 border border-amber-800'
                      }`}
                    >
                      {job.status} ({job.suitability_score}%)
                    </span>
                  </div>
                </div>

                {tier === 'ADJACENT' && (
                  <div className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-md bg-indigo-950/90 text-indigo-300 border border-indigo-700/60">
                    <Sparkles className="w-2.5 h-2.5" />
                    <span>
                      {job.adjacent_role_tag ||
                        `Adjacent Opportunity: ${job.skill_overlap_pct || Math.round(job.suitability_score)}% Skill Overlap`}
                    </span>
                  </div>
                )}

                {tier === 'PUBLIC_INTERNSHIP' && (
                  <div className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-md bg-cyan-950/90 text-cyan-200 border border-cyan-700/60">
                    <Landmark className="w-2.5 h-2.5" aria-hidden="true" />
                    <span>Public Sector</span>
                  </div>
                )}

                {tier === 'DIRECT' && job.adjacent_role_tag === 'Entry-Level / Internship' && (
                  <div className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-md bg-emerald-950/90 text-emerald-200 border border-emerald-700/60">
                    <span>Entry-Level / Internship</span>
                  </div>
                )}

                {job.reason_codes && <EligibilityReview job={job} ka={isKa} />}
                {(job.geo_eligibility || job.contract_mode || job.employment_type || job.remote_type) && (
                  <div className="flex flex-wrap items-center gap-1">
                    {job.reason_codes && <EligibilityReview job={job} ka={isKa} />}
                {(job.geo_eligibility || job.contract_mode) && (() => {
                      const remType = String(job.remote_type || '').toUpperCase();
                      const isGe = job.geo_eligibility === 'Georgia Local' || job.contract_mode === 'GE_LOCAL';
                      const isEu = job.geo_eligibility === 'Europe Remote';
                      const isGlobalB2b = job.contract_mode === 'REMOTE_B2B' || job.geo_eligibility === 'Global Remote';
                      const geoLabel = job.geo_eligibility === 'Region Restricted'
                        ? isKa ? 'რეგიონული შეზღუდვა' : 'Region restricted'
                        : job.geo_eligibility === 'Unconfirmed' && remType === 'REMOTE'
                        ? isKa ? 'დისტანციური — ქვეყანა დასაზუსტებელია' : 'Remote — verify location'
                        : remType === 'UNKNOWN'
                        ? isKa ? 'სამუშაო რეჟიმი უცნობია' : 'Work mode unknown'
                        : !isGe && remType === 'HYBRID'
                        ? isKa ? 'ჰიბრიდული' : 'Hybrid'
                        : !isGe && remType === 'ONSITE'
                        ? isKa ? 'ოფისში' : 'Onsite'
                        : isGe
                        ? remType === 'HYBRID'
                          ? isKa ? '🇬🇪 საქართველო (ჰიბრიდული)' : 'Georgia Hybrid'
                          : remType === 'REMOTE' || job.is_remote
                          ? isKa ? '🇬🇪 დისტანციური (საქართველო)' : 'Remote (Georgia)'
                          : isKa ? '🇬🇪 თბილისი / საქართველო (ოფისი)' : 'Tbilisi / Georgia Onsite'
                        : isEu
                        ? isKa ? '🇪🇺 დისტანციური (EU / EMEA)' : 'Remote (EU/EMEA)'
                        : isGlobalB2b
                        ? isKa ? '🌍 დისტანციური' : 'Remote'
                        : isKa ? '⚠ რეგიონული შეზღუდვა' : 'Geo-Restricted';
                      return (
                        <div
                          title={job.eligibility_note || ''}
                          className={`inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-md border ${
                            isGe
                              ? 'bg-emerald-950/80 text-emerald-200 border-emerald-700/60'
                              : isEu
                              ? 'bg-sky-950/80 text-sky-200 border-sky-700/60'
                              : isGlobalB2b
                              ? 'bg-teal-950/80 text-teal-200 border-teal-700/60'
                              : 'bg-rose-950/70 text-rose-200 border-rose-700/60'
                          }`}
                        >
                          <span>{geoLabel}</span>
                        </div>
                      );
                    })()}
                    {job.employment_type && (() => {
                      const et = String(job.employment_type).toUpperCase();
                      if (!et || et === 'UNKNOWN') return null;
                      const etLabel =
                        et === 'CONTRACT_B2B'
                          ? isKa ? 'კონტრაქტორი / B2B' : 'Contractor / B2B'
                          : et === 'CONTRACT'
                          ? isKa ? 'კონტრაქტი' : 'Contract'
                          : et === 'PART_TIME'
                          ? isKa ? 'ნახევარი განაკვეთი' : 'Part-Time'
                          : et === 'FREELANCE'
                          ? isKa ? 'ფრილანსი' : 'Freelance'
                          : et === 'INTERNSHIP'
                          ? isKa ? 'სტაჟირება' : 'Internship'
                          : isKa ? 'სრული განაკვეთი' : 'Full-Time';
                      return (
                        <span className="inline-flex items-center text-[10px] font-semibold px-2 py-0.5 rounded-md bg-slate-900 text-slate-200 border border-slate-700">
                          {etLabel}
                        </span>
                      );
                    })()}
                    {job.experience_level_band && (() => {
                      const b = String(job.experience_level_band).toUpperCase();
                      const bLabel =
                        b === 'CONFLICT' ? (isKa ? 'გამოცდილების შეუსაბამობა' : 'Experience conflict') : b === 'JUNIOR'
                          ? isKa ? 'ჯუნიორი' : 'Junior'
                          : b === 'MIDDLE'
                          ? isKa ? 'მიდლი' : 'Middle'
                          : b === 'INTERN'
                          ? isKa ? 'სტაჟიორი' : 'Intern'
                          : b === 'LEAD'
                          ? isKa ? 'ლიდი / ხელმძღვანელი+' : 'Lead / Principal+'
                          : isKa ? 'სენიორი' : 'Senior';
                      return (
                        <span
                          className={`inline-flex items-center text-[10px] font-semibold px-2 py-0.5 rounded-md border ${
                            b === 'LEAD'
                              ? 'bg-amber-950/80 text-amber-200 border-amber-700/60'
                              : 'bg-indigo-950/80 text-indigo-200 border-indigo-700/60'
                          }`}
                        >
                          {bLabel}
                        </span>
                      );
                    })()}
                  </div>
                )}

                <h4 className="text-xs font-bold text-white line-clamp-2 leading-snug">{job.title}</h4>
                <div className="text-[11px] text-slate-300 font-medium flex items-center justify-between gap-1">
                  <span className="truncate">{job.company}</span>
                  {typeof job.trust_score === 'number' && (
                    <span
                      title={(job.ghost_job_flags || []).join(' • ') || `Vacancy Trust Score: ${job.trust_score}/100`}
                      className={`text-[9px] font-bold px-1.5 py-0.5 rounded border flex-shrink-0 ${
                        job.trust_badge === 'VERIFIED_HIGH'
                          ? 'bg-emerald-950/80 text-emerald-300 border-emerald-700/70'
                          : job.trust_badge === 'GHOST_RISK'
                          ? 'bg-rose-950/80 text-rose-300 border-rose-700/70'
                          : job.trust_badge === 'CAUTION'
                          ? 'bg-amber-950/80 text-amber-300 border-amber-700/70'
                          : 'bg-slate-900 text-slate-300 border-slate-700'
                      }`}
                    >
                      Trust {job.trust_score}%
                    </span>
                  )}
                </div>
                {job.ghost_job_flags && job.ghost_job_flags.length > 0 && (
                  <div className="text-[10px] text-amber-300/90 bg-amber-950/30 border border-amber-800/40 rounded px-1.5 py-0.5 line-clamp-1">
                    ⚠ {job.ghost_job_flags[0]}
                  </div>
                )}
                {job.verify_links && (
                  <div className="flex flex-wrap items-center gap-2 text-[10px] pt-0.5" onClick={(e) => e.stopPropagation()}>
                    {job.verify_links.linkedin_company && (
                      <a href={job.verify_links.linkedin_company} target="_blank" rel="noopener noreferrer" className="text-sky-400 hover:underline">
                        LinkedIn
                      </a>
                    )}
                    {job.verify_links.glassdoor && (
                      <a href={job.verify_links.glassdoor} target="_blank" rel="noopener noreferrer" className="text-emerald-400 hover:underline">
                        Glassdoor
                      </a>
                    )}
                    {job.verify_links.ge_registry && (
                      <a href={job.verify_links.ge_registry} target="_blank" rel="noopener noreferrer" className="text-amber-300 hover:underline">
                        GE Registry
                      </a>
                    )}
                  </div>
                )}

                {salaryStr ? (
                  <div className="flex items-center gap-1.5 text-[11px] pt-0.5 flex-wrap">
                    <span className="text-emerald-300 font-semibold">{salaryStr}</span>
                    {job.salary_source === 'ai_estimated' || job.salary_estimated_by_ai ? (
                      <span className="text-[9px] px-1.5 py-0.5 rounded bg-amber-950/70 text-amber-200 border border-amber-800/70">
                        AI Estimated
                      </span>
                    ) : (
                      <span className="text-[9px] px-1.5 py-0.5 rounded bg-emerald-950/70 text-emerald-200 border border-emerald-800/70">
                        Verified
                      </span>
                    )}
                  </div>
                ) : (
                  <div className="text-[10px] text-slate-400 pt-0.5">
                    {(job.description_raw || '').includes('არ ითვალისწინებს ანაზღაურებას') ||
                    (job.description_raw || '').toLowerCase().includes('unpaid')
                      ? 'Salary: Unpaid Internship'
                      : 'Salary: Not Listed'}
                  </div>
                )}

                <div className="flex items-center gap-2 flex-wrap">
                  {(() => {
                    const posted = formatPostedBadge(job, lang);
                    if (!posted) return null;
                    return (
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded-md border ${
                          posted.isFresh
                            ? 'bg-emerald-950/60 border-emerald-700/60 text-emerald-300 font-semibold'
                            : 'bg-slate-900 border-slate-800 text-slate-300'
                        }`}
                      >
                        {t('discovery.published')}: {posted.label}
                      </span>
                    );
                  })()}
                  {job.deadline_text && (
                    <span className="text-[10px] text-amber-200 bg-amber-950/50 border border-amber-800/60 px-2 py-0.5 rounded-md">
                      {t('discovery.deadline')}: {job.deadline_text}
                    </span>
                  )}
                </div>

                <div className="text-[10px] text-slate-300 line-clamp-2 pt-1 border-t border-slate-800/60">
                  <span>{job.match_rationale}</span>
                </div>

                {/* Explainable Match Gates, Gaps & 1-Click Skill-Gap Action Chips */}
                {(() => {
                  const matchedList = (job.matched_skills?.length ? job.matched_skills : job.recommendation_breakdown?.matched_skills) || [];
                  const missingList = (job.missing_skills?.length ? job.missing_skills : job.recommendation_breakdown?.missing_skills) || [];
                  const gates = job.match_explanation || [];
                  const allGaps = job.gaps || [];
                  const structuralGaps = allGaps.filter((gp) => gp.category.toLowerCase() !== 'skills');
                  const isExpanded = expandedExplainId === job.id;
                  if (!matchedList.length && !missingList.length && !gates.length && !allGaps.length) return null;
                  return (
                    <div className="pt-1.5 space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-1">
                        <div className="flex flex-wrap items-center gap-1">
                          {gates.map((g) => (
                            <span
                              key={g.gate}
                              title={g.reason || `${formatGateLabel(g.gate)}: ${g.passed ? 'Passed' : 'Flagged'}`}
                              className={`inline-flex items-center gap-0.5 text-[9px] px-1.5 py-0.5 rounded border font-semibold ${
                                g.passed
                                  ? 'bg-emerald-950/50 border-emerald-800/70 text-emerald-300'
                                  : 'bg-rose-950/50 border-rose-800/70 text-rose-300'
                              }`}
                            >
                              <ShieldCheck className="w-2.5 h-2.5" aria-hidden="true" />
                              <span>{g.passed ? '✓' : '!'} {formatGateLabel(g.gate)}</span>
                            </span>
                          ))}
                        </div>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setExpandedExplainId(isExpanded ? null : job.id);
                          }}
                          className="inline-flex items-center gap-0.5 text-[9px] font-semibold text-sky-300 hover:text-sky-200"
                          title="Inspect full match gates, matched skills, and skill gaps"
                        >
                          <span>Why {Math.round(job.suitability_score)}%?</span>
                          {isExpanded ? <ChevronUp className="w-2.5 h-2.5" /> : <ChevronDown className="w-2.5 h-2.5" />}
                        </button>
                      </div>

                      {matchedList.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {matchedList.slice(0, isExpanded ? 10 : 3).map((sk) => (
                            <span
                              key={sk}
                              className="text-[9px] px-1.5 py-0.5 rounded bg-emerald-950/60 border border-emerald-800/60 text-emerald-300 font-medium"
                            >
                              ✓ {sk}
                            </span>
                          ))}
                        </div>
                      )}

                      {missingList.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {missingList.slice(0, isExpanded ? 8 : 3).map((sk) => {
                            const added = addedPlanSkills.has(sk.toLowerCase());
                            return (
                              <button
                                key={sk}
                                type="button"
                                onClick={(e) => void handleAddSkillToPlan(e, sk, job.title)}
                                title={`Add "${sk}" to your 7-day Skill Action Plan`}
                                className={`text-[9px] px-1.5 py-0.5 rounded border font-semibold transition-colors ${
                                  added
                                    ? 'bg-emerald-950/70 border-emerald-700 text-emerald-300'
                                    : 'bg-amber-950/50 border-amber-700/60 text-amber-200 hover:bg-amber-900/60'
                                }`}
                              >
                                {added ? `✓ ${sk} in Plan` : `△ ${sk} +Plan`}
                              </button>
                            );
                          })}
                        </div>
                      )}

                      {structuralGaps.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {structuralGaps.slice(0, isExpanded ? 6 : 2).map((gp, idx) => (
                            <span
                              key={`${gp.category}-${idx}`}
                              title={gp.detail}
                              className={`text-[9px] px-1.5 py-0.5 rounded border font-medium truncate max-w-full ${
                                gp.severity === 'high'
                                  ? 'bg-rose-950/60 border-rose-800/70 text-rose-200'
                                  : 'bg-amber-950/50 border-amber-800/60 text-amber-200'
                              }`}
                            >
                              ⚠ {gp.category}: {gp.detail}
                            </span>
                          ))}
                        </div>
                      )}

                      {isExpanded && (
                        <div
                          onClick={(e) => e.stopPropagation()}
                          className="p-2 rounded-lg bg-slate-900/90 border border-slate-700/80 space-y-1 text-[10px] text-slate-300"
                        >
                          <div className="font-bold text-white">
                            Explainable Match ({Math.round(job.suitability_score)}% {tier} · {Math.round(100 - job.suitability_score)}% gap)
                          </div>
                          {gates.map((g) => (
                            <div key={g.gate} className="flex items-start justify-between gap-2">
                              <span className={g.passed ? 'text-emerald-300' : 'text-rose-300'}>
                                {g.passed ? '✓' : '✗'} {formatGateLabel(g.gate)}
                              </span>
                              <span className="text-slate-400 text-right">
                                {g.reason || (g.metadata?.label ? String(g.metadata.label) : 'Passed')}
                              </span>
                            </div>
                          ))}
                          {allGaps.length > 0 && (
                            <div className="pt-1 border-t border-slate-800 space-y-0.5">
                              <div className="font-semibold text-amber-300">Identified Gaps:</div>
                              {allGaps.map((gp, idx) => (
                                <div key={`gap-d-${idx}`} className="text-slate-300">
                                  • <strong>{gp.category}:</strong> {gp.detail}
                                </div>
                              ))}
                            </div>
                          )}
                          {job.recommendation_breakdown?.language_compatibility && (
                            <div className="text-slate-400">
                              Languages: <strong className="text-slate-200">{job.recommendation_breakdown.language_compatibility}</strong>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })()}
              </div>

              <div className="pt-2 mt-2 border-t border-slate-800/60 space-y-2 text-[10px]">
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectJob(job);
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-950/80 hover:bg-emerald-700 text-emerald-200 hover:text-white border border-emerald-700/70 font-semibold transition-colors"
                    title="Load this vacancy into the Audit & CV Tailor workspace below"
                  >
                    <Sparkles className="w-3 h-3" aria-hidden="true" />
                    <span>Tailor CV &amp; Audit</span>
                  </button>
                  <span className="text-slate-300">Lang: {(job.language_requirements || []).join(', ') || 'EN'}</span>
                </div>

                <div className="flex items-center gap-1.5 pt-1">
                  {job.delivery_channel === 'EMAIL' ||
                  Boolean(job.target_email) ||
                  /\b[A-Za-z0-9._%+-]+@(?!jobs\.ge|hr\.ge|headhunter\.ge|hr\.gov\.ge|example\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/i.test(
                    job.description_raw || ''
                  ) ? (
                    <>
                      <button
                        type="button"
                        disabled={draftingJobId === job.id}
                        onClick={(e) => {
                          e.stopPropagation();
                          onDraftInGmail(job);
                        }}
                        className="flex-1 flex items-center justify-center gap-1 py-1.5 px-2 rounded-lg bg-rose-700 hover:bg-rose-500 text-white font-semibold transition-colors disabled:opacity-50"
                        title="Generate Tailored Word CV (.docx) + Cover Letter and save Gmail Draft"
                      >
                        <Mail className="w-3 h-3" aria-hidden="true" />
                        <span>{draftingJobId === job.id ? 'Preparing...' : 'Draft Mail'}</span>
                      </button>
                      <a
                        href={job.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        onClick={(e) => e.stopPropagation()}
                        className="flex-1 flex items-center justify-center gap-1 py-1.5 px-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-100 border border-slate-700 font-semibold transition-colors"
                        aria-label={`See job posting for ${job.title}`}
                        title="Open live job page in new tab"
                      >
                        <ExternalLink className="w-3 h-3" aria-hidden="true" />
                        <span>See Job</span>
                      </a>
                    </>
                  ) : (
                    <a
                      href={job.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      onClick={(e) => e.stopPropagation()}
                      className="flex-1 flex items-center justify-center gap-1 py-1.5 px-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-100 border border-slate-700 font-semibold transition-colors"
                      aria-label={`Open original posting for ${job.title}`}
                      title="Open live job page in new tab"
                    >
                      <ExternalLink className="w-3 h-3" aria-hidden="true" />
                      <span>See Job ({job.portal})</span>
                    </a>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
      )}

      {/* Server-Side Pagination Bar */}
      {!needsProfileOnboarding && onPageChange && (totalJobs ?? filteredDbJobs.length) > 0 && (
        <div className="flex flex-col sm:flex-row items-center justify-between gap-2 pt-3 border-t border-slate-800/80 text-xs">
          <span className="text-slate-400">
            Page <strong className="text-white">{page}</strong> of <strong className="text-white">{totalPages}</strong> &bull;{' '}
            <strong className="text-emerald-300">{totalJobs ?? filteredDbJobs.length}</strong> total matching opportunities
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => onPageChange(Math.max(1, page - 1))}
              className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-300 hover:text-white disabled:opacity-40"
            >
              Previous
            </button>
            {(() => {
              const totalP = Math.max(1, totalPages || 1);
              const winStart = Math.max(1, Math.min(page - 2, totalP - 4));
              const winEnd = Math.min(totalP, winStart + 4);
              const pages: number[] = [];
              for (let p = winStart; p <= winEnd; p++) pages.push(p);
              return (
                <>
                  {winStart > 1 && (
                    <>
                      <button
                        type="button"
                        onClick={() => onPageChange(1)}
                        className="px-2.5 py-1.5 rounded-lg font-semibold bg-slate-950 border border-slate-800 text-slate-300 hover:text-white"
                      >
                        1
                      </button>
                      {winStart > 2 && <span className="px-1 text-slate-400">...</span>}
                    </>
                  )}
                  {pages.map((pNum) => (
                    <button
                      key={pNum}
                      type="button"
                      onClick={() => onPageChange(pNum)}
                      className={`px-2.5 py-1.5 rounded-lg font-semibold ${
                        pNum === page
                          ? 'bg-emerald-700 text-white'
                          : 'bg-slate-950 border border-slate-800 text-slate-300 hover:text-white'
                      }`}
                    >
                      {pNum}
                    </button>
                  ))}
                  {winEnd < totalP && (
                    <>
                      {winEnd < totalP - 1 && <span className="px-1 text-slate-400">...</span>}
                      <button
                        type="button"
                        onClick={() => onPageChange(totalP)}
                        className="px-2.5 py-1.5 rounded-lg font-semibold bg-slate-950 border border-slate-800 text-slate-300 hover:text-white"
                      >
                        {totalP}
                      </button>
                    </>
                  )}
                </>
              );
            })()}
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => onPageChange(Math.min(totalPages, page + 1))}
              className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-300 hover:text-white disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
