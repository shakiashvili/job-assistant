/// <reference types="vite/client" />
import {
  GroundTruth,
  JobAuditResponse,
  GenerateAnswersResponse,
  ScreeningQuestion,
  ApplicationItem,
  PortalVacancyItem,
  SkillsPresetItem,
  DbJobPosting,
  JobSearchParams,
  PaginatedJobsResponse,
  ParsedSkillsTaxonomy,
  ScraperSourceHealthItem,
  UserProfile,
  AuthResponse,
  SkillActionPlan,
  InterviewBrief,
  PlatformMetrics,
  AdminUser,
  CVVersionItem,
  CandidateAnalyticsResponse,
  AIMetricsResponse,
  BulletDiffItem,
  ATSParseReport,
  SavedSearchItem,
  NotificationItem,
  B2BTaxCalculatorResponse,
  TimezoneMatrixResponse,
  B2BProposalResponse,
  B2BFxRatesResponse,
  B2BInvoiceResponse,
} from '../types';

function resolveDefaultBackendOrigin(): string {
  const configured = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '');
  if (configured) return configured;
  if (typeof window !== 'undefined' && window.location) {
    const host = window.location.hostname;
    if (host === '127.0.0.1' || host === 'localhost') {
      return `http://${host}:8000`;
    }
  }
  return 'http://127.0.0.1:8000';
}

export const BACKEND_ORIGIN = resolveDefaultBackendOrigin();
const API_BASE = `${BACKEND_ORIGIN}/api`;
const LEGACY_ACCESS_TOKEN_KEY = 'talentflow_token';
const LEGACY_REFRESH_TOKEN_KEY = 'talentflow_refresh_token';

// Access JWT is kept strictly in module memory (never persisted to localStorage) to eliminate XSS token exfiltration.
// Long-lived sessions survive reloads via the server-managed HttpOnly refresh cookie (/api/auth/refresh).
let memoryAccessToken: string | null = null;

export function getAccessToken(): string | null {
  return memoryAccessToken;
}

export function setAccessToken(token: string | null): void {
  memoryAccessToken = token ? token.trim() : null;
  try {
    localStorage.removeItem(LEGACY_ACCESS_TOKEN_KEY);
    localStorage.removeItem(LEGACY_REFRESH_TOKEN_KEY);
  } catch {
    // Ignore storage access errors in restricted environments
  }
}

function saveAuthTokens(data: AuthResponse): void {
  setAccessToken(data.access_token || null);
}

export function getAuthHeaders(): HeadersInit {
  const token = memoryAccessToken;
  return token
    ? { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }
    : { 'Content-Type': 'application/json' };
}

let inFlightRefresh: Promise<boolean> | null = null;

export async function refreshAccessToken(): Promise<boolean> {
  if (inFlightRefresh) return inFlightRefresh;
  let legacyRefreshToken: string | null = null;
  try {
    legacyRefreshToken = localStorage.getItem(LEGACY_REFRESH_TOKEN_KEY);
  } catch {
    legacyRefreshToken = null;
  }
  inFlightRefresh = (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: legacyRefreshToken ? JSON.stringify({ refresh_token: legacyRefreshToken }) : '{}',
      });
      if (!res.ok) return false;
      saveAuthTokens(await res.json());
      return true;
    } catch {
      return false;
    } finally {
      inFlightRefresh = null;
    }
  })();
  return inFlightRefresh;
}

const DEFAULT_READ_TIMEOUT_MS = 15000;
const AI_OPERATION_TIMEOUT_MS = 60000;
const RETRYABLE_HTTP_STATUSES = new Set([502, 503, 504]);

function isLongRunningUrl(url: string): boolean {
  return /\/(audit|prepare-interview|mock-answer|generate-action-plan|optimize-linkedin|ai-optimize|generate-edition|import-preview|translate-ka|scrape|send-digest|generate-answers|generate-outreach|b2b\/proposal)/.test(
    url
  );
}

async function fetchWithTimeout(url: string, init: RequestInit, timeoutMs: number): Promise<Response> {
  if (typeof AbortController === 'undefined') {
    return fetch(url, init);
  }
  const controller = new AbortController();
  const externalSignal = init.signal;
  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener('abort', onExternalAbort, { once: true });
    }
  }
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
    if (externalSignal) {
      externalSignal.removeEventListener('abort', onExternalAbort);
    }
  }
}

/** Fetch wrapper with automatic Bearer injection, timeout, GET backoff retries, and single-flight 401 refresh retry. */
export async function apiFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const withAuth = (token: string | null): Headers => {
    const h = new Headers(init.headers || {});
    if (token) h.set('Authorization', `Bearer ${token}`);
    return h;
  };
  const method = (init.method || 'GET').toUpperCase();
  const isIdempotentRead = method === 'GET' || method === 'HEAD';
  const timeoutMs = isLongRunningUrl(url) || !isIdempotentRead ? AI_OPERATION_TIMEOUT_MS : DEFAULT_READ_TIMEOUT_MS;
  const maxAttempts = isIdempotentRead ? 3 : 1;

  const executeAttempt = async (token: string | null): Promise<Response> => {
    const baseDelayMs = import.meta.env.MODE === 'test' ? 10 : 400;
    let lastError: unknown = null;
    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      try {
        const res = await fetchWithTimeout(url, { ...init, headers: withAuth(token) }, timeoutMs);
        if (isIdempotentRead && RETRYABLE_HTTP_STATUSES.has(res.status) && attempt < maxAttempts - 1) {
          await new Promise((resolve) => setTimeout(resolve, baseDelayMs * Math.pow(2, attempt)));
          continue;
        }
        return res;
      } catch (err: any) {
        if (init.signal?.aborted) throw err;
        lastError = err;
        if (isIdempotentRead && attempt < maxAttempts - 1) {
          await new Promise((resolve) => setTimeout(resolve, baseDelayMs * Math.pow(2, attempt)));
          continue;
        }
        throw err;
      }
    }
    throw lastError;
  };

  let res = await executeAttempt(memoryAccessToken);
  if (res.status === 401 && !url.includes('/auth/refresh') && !url.includes('/auth/login')) {
    if (await refreshAccessToken()) {
      res = await executeAttempt(memoryAccessToken);
    } else {
      logoutUser();
      window.dispatchEvent(new Event('talentflow:auth-expired'));
    }
  }
  return res;
}

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(message: string, status = 0) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = message;
  }
}

export async function downloadAuthorizedFile(relativeOrFullUrl: string, filename: string): Promise<void> {
  const targetUrl = relativeOrFullUrl.startsWith('http') ? relativeOrFullUrl : `${BACKEND_ORIGIN}${relativeOrFullUrl}`;
  const res = await apiFetch(targetUrl);
  if (!res.ok) {
    throw new ApiError(await readErrorDetail(res, `HTTP ${res.status}`), res.status);
  }
  const blob = await res.blob();
  const blobUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = blobUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(blobUrl), 10000);
}

async function readErrorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const data = await res.json();
    if (data?.detail) return String(data.detail);
  } catch (parseErr) {
    console.debug('Error response was not JSON:', parseErr);
  }
  return fallback;
}

export async function apiJson<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    errorMessage?: string;
    signal?: AbortSignal;
    fallbackValue?: T;
    rawBody?: BodyInit;
  } = {}
): Promise<T> {
  const { method = 'GET', body, errorMessage = 'Request failed', signal, fallbackValue, rawBody } = options;
  const init: RequestInit = { method, signal };
  if (rawBody !== undefined) {
    init.body = rawBody;
  } else {
    init.headers = getAuthHeaders();
    if (body !== undefined) init.body = JSON.stringify(body);
  }
  const res = await apiFetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    if (fallbackValue !== undefined) return fallbackValue;
    throw new Error(await readErrorDetail(res, errorMessage));
  }
  return res.json();
}

async function apiVoid(path: string, method: string, errorMessage?: string): Promise<void> {
  const res = await apiFetch(`${API_BASE}${path}`, { method, headers: getAuthHeaders() });
  if (!res.ok && errorMessage) throw new Error(await readErrorDetail(res, errorMessage));
}

async function authPost<T>(path: string, body: unknown, errorMessage: string, persistTokens = true): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    credentials: persistTokens ? 'include' : undefined,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await readErrorDetail(res, errorMessage));
  const data: T = await res.json();
  if (persistTokens) saveAuthTokens(data as unknown as AuthResponse);
  return data;
}

export async function fetchHealth(): Promise<{
  status: string;
  gemini: { connected: boolean; model: string; mode: string };
  ai?: {
    connected: boolean;
    active_provider: string;
    active_model: string;
    mode: string;
    fallback_provider?: string | null;
    providers?: Record<string, { configured: boolean; model: string; free_tier: boolean }>;
  };
}> {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) throw new Error('Backend offline');
  return res.json();
}

export const fetchVacancies = (): Promise<PortalVacancyItem[]> =>
  apiJson('/vacancies', { errorMessage: 'Failed to fetch portal vacancies' });

export const fetchGroundTruth = (): Promise<GroundTruth> =>
  apiJson('/ground-truth', { errorMessage: 'Failed to fetch ground truth' });

export async function saveGroundTruth(data: GroundTruth, onSync?: (failed: boolean) => void): Promise<GroundTruth> {
  const json = await apiJson<{ data: GroundTruth; synced_cv_versions?: number | null }>('/ground-truth', {
    method: 'PUT',
    body: data,
    errorMessage: 'Failed to update ground truth',
  });
  if (typeof window !== 'undefined') {
    window.dispatchEvent(
      new CustomEvent('talentflow:profile-updated', { detail: { syncedCvVersions: json.synced_cv_versions || 0 } })
    );
  }
  onSync?.(json.synced_cv_versions === null);
  return json.data;
}

export const regenerateProfileDocuments = () =>
  apiJson<{ synced_cv_versions: number }>('/ground-truth/regenerate', { method: 'POST' });

export const fetchSkillsMd = (): Promise<{ filename: string; content: string; extracted_skills: string[] }> =>
  apiJson('/skills-md', { errorMessage: 'Failed to load skills.md' });

export async function fetchSkillsPresets(): Promise<{ presets: SkillsPresetItem[] }> {
  const res = await fetch(`${API_BASE}/skills-md/presets`);
  return res.ok ? res.json() : { presets: [] };
}

export const applySkillsPreset = (
  presetId: string
): Promise<{ status: string; preset_id: string; content: string; extracted_skills: string[]; ground_truth: GroundTruth; message: string }> =>
  apiJson(`/skills-md/preset/${presetId}`, { method: 'POST', errorMessage: 'Failed to apply skills preset' });

export const saveSkillsMdText = (
  content: string
): Promise<{ status: string; message: string; extracted_skills: string[]; ground_truth: GroundTruth }> =>
  apiJson('/skills-md', { method: 'POST', body: { content }, errorMessage: 'Failed to save skills.md' });

export async function uploadSkillsMdFile(file: File): Promise<{
  status: string;
  filename: string;
  content: string;
  extracted_skills: string[];
  parsed_skills?: ParsedSkillsTaxonomy;
  scrape_summary?: any;
  message: string;
}> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('run_live_scrape', 'false');
  const data = await apiJson<any>('/profile/upload-skills', {
    method: 'POST',
    rawBody: formData,
    errorMessage: 'Failed to upload .md file',
  });
  const allSkills: string[] = data.parsed_skills?.all_skills || [];
  return {
    status: data.status,
    filename: data.filename || file.name,
    content: data.raw_markdown || '',
    extracted_skills: allSkills,
    parsed_skills: data.parsed_skills,
    scrape_summary: data.scrape_summary,
    message: `Uploaded ${file.name} into SQLite CandidateProfile (${allSkills.length} skills indexed)!`,
  };
}

export const fetchDbProfile = (): Promise<{
  id: number;
  profile_uploaded?: boolean;
  raw_markdown: string;
  parsed_skills: ParsedSkillsTaxonomy;
  updated_at: string;
}> => apiJson('/profile', { errorMessage: 'Failed to load CandidateProfile from DB' });

export const fetchProfileIntelligence = (): Promise<import('../types').ProfileIntelligenceResponse> =>
  apiJson('/profile/intelligence', { errorMessage: 'Failed to load profile intelligence' });

export async function previewProfileImport(file: File): Promise<import('../types').ProfileImportPreviewResponse> {
  const formData = new FormData();
  formData.append('file', file);
  return apiJson('/profile/import-preview', {
    method: 'POST',
    rawBody: formData,
    errorMessage: 'Failed to extract CV preview',
  });
}

export const applyProfileImport = (payload: {
  revision?: string;
  filename: string;
  extracted: Record<string, any>;
  section_modes: Record<string, string>;
}): Promise<{ status: string; synced_cv_versions: number | null; data: GroundTruth; intelligence: import('../types').ProfileIntelligenceResponse }> =>
  apiJson('/profile/import-apply', {
    method: 'POST',
    body: payload,
    errorMessage: 'Failed to apply reviewed profile import',
  });

export const translateProfileToGeorgian = (): Promise<{
  status: string;
  profile_ka: import('../types').GeorgianProfile;
  generation_mode: string;
}> =>
  apiJson('/profile/translate-ka', {
    method: 'POST',
    errorMessage: 'Failed to auto-translate profile to Georgian',
  });

export async function fetchScrapedJobs(
  params?: JobSearchParams | string,
  signal?: AbortSignal
): Promise<PaginatedJobsResponse> {
  const qs = new URLSearchParams();
  if (typeof params === 'string') {
    if (params && params !== 'ALL') qs.set('status', params);
  } else if (params) {
    const entries: Array<[string, string | number | boolean | undefined]> = [
      ['page', params.page],
      ['limit', params.limit],
      ['portal', params.portal !== 'ALL' ? params.portal : undefined],
      ['market', params.market !== 'ALL' ? params.market : undefined],
      ['status', params.status !== 'ALL' ? params.status : undefined],
      ['min_score', params.min_score],
      ['include_filtered', params.include_filtered ? 'true' : undefined],
      ['include_dismissed', params.include_dismissed ? 'true' : undefined],
      ['industry', params.industry && params.industry !== 'ALL' ? params.industry : undefined],
      ['tier', params.tier !== 'ALL' ? params.tier : undefined],
      ['search', params.search?.trim()],
      ['country', params.country?.trim()],
      ['city', params.city?.trim()],
      ['remote_type', params.remote_type !== 'ALL' ? params.remote_type : undefined],
      ['salary_min', params.salary_min && params.salary_min > 0 ? params.salary_min : undefined],
      ['language', params.language && params.language !== 'ALL' ? params.language.trim() : undefined],
      ['technology', params.technology?.trim()],
      ['experience_level', params.experience_level !== 'ALL' ? params.experience_level : undefined],
      ['employment_type', params.employment_type !== 'ALL' ? params.employment_type : undefined],
      ['sort_by', params.sort_by],
      ['posted_within_days', params.posted_within_days && params.posted_within_days > 0 ? params.posted_within_days : undefined],
      ['only_new', params.only_new ? 'true' : undefined],
      ['only_saved', params.only_saved ? 'true' : undefined],
      ['needs_review', params.needs_review ? 'true' : undefined],
      ['b2b_only', params.b2b_only ? 'true' : undefined],
      ['geo_eligible_only', params.geo_eligible_only ? 'true' : undefined],
    ];
    for (const [k, v] of entries) {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    }
  }
  const queryStr = qs.toString() ? `?${qs.toString()}` : '';
  const data = await apiJson<PaginatedJobsResponse | DbJobPosting[]>(`/jobs${queryStr}`, {
    signal,
    errorMessage: 'Failed to load vacancies',
  });
  return Array.isArray(data)
    ? { items: data, total: data.length, page: 1, limit: data.length || 12, total_pages: 1 }
    : data;
}

export const fetchScraperSourceHealth = (): Promise<{ sources: ScraperSourceHealthItem[]; default_portals: string[] }> =>
  apiJson('/jobs/sources/health', { errorMessage: 'Failed to fetch source health' });

export const triggerAsyncScrape = (allowNetwork = true): Promise<{ task_id: string; status: string; deduplicated?: boolean }> =>
  apiJson('/jobs/scrape/async', { method: 'POST', body: { allow_network: allowNetwork }, errorMessage: 'Failed to start background scraper' });

export const fetchScrapeTaskStatus = (
  taskId: string
): Promise<{
  task_id: string;
  status: string;
  progress_pct?: number;
  total_processed: number;
  staged_count: number;
  filtered_out_count: number;
  error_message?: string | null;
}> => apiJson(`/jobs/scrape/status/${encodeURIComponent(taskId)}`, { errorMessage: 'Failed to check scrape task status' });

export const fetchGeneratedResumes = (): Promise<
  Array<{ filename: string; url: string; docx_url?: string | null; html_url?: string | null; size_kb: number }>
> => apiJson('/resumes/generated', { fallbackValue: [] });

export const fetchMyCvs = (): Promise<Array<{ filename: string; url: string; ext: string; size_kb: number }>> =>
  apiJson('/resumes/my-cvs', { fallbackValue: [] });

export function uploadPersonalCv(file: File): Promise<{ status: string; filename: string; url: string; ext: string; size_kb: number }> {
  const formData = new FormData();
  formData.append('file', file);
  return apiJson('/resumes/my-cvs/upload', { method: 'POST', rawBody: formData, errorMessage: 'Failed to upload CV' });
}

export const deletePersonalCv = (filename: string): Promise<void> =>
  apiVoid(`/resumes/my-cvs/${encodeURIComponent(filename)}`, 'DELETE', 'Failed to delete CV');

export const generateCvEdition = (params: {
  edition: 'ats' | 'recruiter' | 'tailored';
  target_role?: string;
  target_company?: string;
  job_description?: string;
  job_url?: string;
  cv_language?: 'en' | 'ka' | 'auto';
  include_letters?: boolean;
}): Promise<{
  status: string;
  edition: string;
  company: string;
  title: string;
  subject: string;
  include_letters?: boolean;
  cover_letter: string;
  motivational_letter?: string;
  cv_language: string;
  docx_filename: string;
  docx_url: string;
  pdf_filename: string;
  pdf_url: string;
  html_preview_url?: string;
  cv_version_id?: number | null;
  cv_sections?: Record<string, any>;
  rendered_html?: string;
  bullet_diffs?: BulletDiffItem[];
  ats_parse_report?: ATSParseReport;
  matched_skills?: string[];
  missing_skills?: string[];
  generation_mode?: string;
  fallback_reason?: string | null;
  url_fetched?: boolean;
  url_fetch_warning?: string | null;
  extracted_description_preview?: string;
  persistence_status?: string;
  persistence_error?: string | null;
}> => apiJson('/resumes/generate-edition', { method: 'POST', body: params, errorMessage: 'Failed to generate CV edition' });

export const exportCoverLetterFile = (params: {
  letter_text: string;
  title?: string;
  company?: string;
  format: 'docx' | 'pdf';
  cv_language?: 'en' | 'ka';
}): Promise<{ filename: string; url: string; format: string }> =>
  apiJson('/resumes/export-letter', {
    method: 'POST',
    body: params,
    errorMessage: 'Failed to export cover letter',
  });

export const prepareJobEmailPackage = (
  jobId: number,
  cvLanguage = 'auto'
): Promise<{
  company: string;
  title: string;
  recipient_email: string;
  subject: string;
  cover_letter: string;
  motivational_letter?: string;
  cv_language: string;
  docx_filename: string;
  docx_url: string;
  pdf_filename: string;
  pdf_url: string;
  gmail_draft_saved?: boolean;
  gmail_draft_id?: string | null;
  gmail_drafts_url?: string | null;
  attached_files?: string[];
  draft_mode_used?: string;
  draft_error?: string | null;
}> =>
  apiJson(`/jobs/${jobId}/prepare-email-package?cv_language=${encodeURIComponent(cvLanguage)}`, {
    method: 'POST',
    errorMessage: 'Failed to prepare Gmail application package',
  });

export const auditJob = (params: {
  raw_text?: string;
  job_url?: string;
  job_title?: string;
  company?: string;
  variant?: string;
  skills_md_override?: string;
  cv_language?: 'en' | 'ka';
}): Promise<JobAuditResponse> => apiJson('/audit-job', { method: 'POST', body: params, errorMessage: 'Audit failed' });

export const generateAnswers = (params: {
  questions: ScreeningQuestion[];
  job_title?: string;
  company?: string;
  job_description?: string;
  portal?: string;
  variant?: string;
  cv_language?: 'en' | 'ka';
}): Promise<GenerateAnswersResponse> =>
  apiJson('/generate-answers', { method: 'POST', body: params, errorMessage: 'Failed to generate screening answers' });

export const fetchApplications = (): Promise<ApplicationItem[]> =>
  apiJson('/applications', { errorMessage: 'Failed to fetch applications' });

export const fetchApplicationAnalytics = (): Promise<{
  total_tracked: number;
  applications_submitted: number;
  awaiting_response: number;
  interviews_received: number;
  offers_received: number;
  rejections: number;
  withdrawn: number;
  response_rate_pct: number;
  interview_conversion_rate_pct: number;
  offer_rate_pct: number;
  by_status: Record<string, number>;
}> => apiJson('/applications/analytics', { errorMessage: 'Failed to fetch tracker analytics' });

export const getExportApplicationsUrl = (format: 'json' | 'csv' = 'csv'): string =>
  `${API_BASE}/applications/export?format=${format}`;

export async function downloadApplicationsExport(format: 'json' | 'csv' = 'csv'): Promise<void> {
  const res = await apiFetch(`${API_BASE}/applications/export?format=${format}`, { headers: getAuthHeaders() });
  if (!res.ok) throw new Error('Failed to export applications');
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = `talentflow_applications.${format}`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const createApplication = (app: Partial<ApplicationItem>): Promise<ApplicationItem> =>
  apiJson('/applications', { method: 'POST', body: app, errorMessage: 'Failed to create application' });

export const updateApplication = (id: string, update: Partial<ApplicationItem>): Promise<ApplicationItem> =>
  apiJson(`/applications/${id}`, { method: 'PUT', body: update, errorMessage: 'Failed to update application' });

export const deleteApplication = (id: string): Promise<void> =>
  apiVoid(`/applications/${id}`, 'DELETE', 'Failed to delete application');

export const fetchGoogleCalendarStatus = (): Promise<{
  connected: boolean;
  google_oauth_configured: boolean;
  instant_link_ready?: boolean;
  ics_export_ready?: boolean;
  email: string;
  auth_url: string;
}> => apiJson('/applications/calendar/status', { errorMessage: 'Failed to fetch Google Calendar status' });

export const fetchIntegrationsStatus = (): Promise<{
  profile: { uploaded: boolean; full_name: string; primary_role: string; skills_count: number; education_count: number };
  google_calendar: {
    oauth_connected: boolean;
    oauth_configured: boolean;
    instant_link_ready: boolean;
    ics_export_ready: boolean;
    email: string;
    test_event_url: string;
  };
  email: { oauth_connected: boolean; smtp_configured: boolean; eml_fallback_ready: boolean; mode: string };
  ai: { connected: boolean; active_provider: string; active_model: string; mode: string };
  database: { alembic_version: string; integrity_ok: boolean; foreign_key_errors: number };
}> => apiJson('/applications/integrations/status', { errorMessage: 'Failed to fetch integrations status' });

export async function downloadApplicationCalendarIcs(
  appId: string,
  kind: 'interview' | 'followup' = 'interview',
  durationMinutes = 45,
  timeZone?: string
): Promise<void> {
  const tz = timeZone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Tbilisi';
  const res = await apiFetch(
    `${API_BASE}/applications/${encodeURIComponent(appId)}/calendar.ics?kind=${encodeURIComponent(kind)}&duration_minutes=${durationMinutes}&time_zone=${encodeURIComponent(tz)}`
  );
  if (!res.ok) throw new Error('Failed to download .ics calendar invite');
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${kind}_${appId}.ics`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const prepareInterviewFromJd = (payload: {
  company: string;
  role: string;
  job_description: string;
  job_url?: string;
  portal?: string;
  round_type?: string;
  language?: 'auto' | 'en' | 'ka';
}): Promise<import('../types').InterviewBrief & { application_id: string; company: string; role: string }> =>
  apiJson('/applications/prepare-interview-from-jd', {
    method: 'POST',
    body: payload,
    errorMessage: 'Failed to prepare interview pack from pasted JD',
  });

export const fetchGoogleOAuthConsentUrl = (): Promise<{ authorization_url: string }> =>
  apiJson('/auth/google/login', { errorMessage: 'Failed to obtain Google OAuth consent URL' });

export const createApplicationCalendarEvent = (
  appId: string,
  payload: {
    interview_date?: string;
    duration_minutes?: number;
    summary?: string;
    description?: string;
    location?: string;
    attendee_email?: string;
    invite_recruiter?: boolean;
    create_prep_reminder?: boolean;
    time_zone?: string;
  }
): Promise<{
  created_in_google_calendar: boolean;
  oauth_connected: boolean;
  needs_oauth: boolean;
  event_id?: string | null;
  prep_event_id?: string | null;
  html_link: string;
  prep_html_link?: string;
  google_calendar_template_url: string;
  start_iso: string;
  end_iso: string;
  message: string;
}> =>
  apiJson(`/applications/${appId}/calendar-event`, {
    method: 'POST',
    body: payload,
    errorMessage: 'Failed to schedule interview in Google Calendar',
  });

// --- Authentication & User API ---

export const loginUser = (email: string, password: string): Promise<AuthResponse> =>
  authPost('/auth/login', { email, password }, 'Invalid email or password');

export const registerUser = (email: string, password: string, full_name: string): Promise<AuthResponse> =>
  authPost('/auth/register', { email, password, full_name }, 'Registration failed');

export const sendOtp = (email: string): Promise<{ status: string; delivered: boolean; smtp_configured: boolean; message: string }> =>
  authPost('/auth/send-otp', { email }, 'Failed to send OTP code', false);

export const verifyOtp = (email: string, otp_code: string): Promise<AuthResponse> =>
  authPost('/auth/verify-otp', { email, otp_code }, 'Invalid or expired OTP code');

export async function fetchSmtpStatus(): Promise<{
  smtp_configured: boolean;
  otp_enabled?: boolean;
  otp_available?: boolean;
  provider?: string;
  can_configure_local_smtp?: boolean;
  setup_hint?: string;
}> {
  try {
    const res = await fetch(`${API_BASE}/auth/smtp-status`);
    if (res.ok) return res.json();
  } catch {
    // network error handled below
  }
  return { smtp_configured: false, otp_enabled: true, otp_available: false, provider: 'none', can_configure_local_smtp: true };
}

export const configureSmtp = (
  gmail_user: string,
  gmail_app_password: string
): Promise<{ status: string; smtp_configured: boolean; sender_masked: string; message: string }> =>
  apiJson('/auth/configure-smtp', {
    method: 'POST',
    body: { gmail_user, gmail_app_password },
    errorMessage: 'Failed to verify Gmail SMTP credentials',
  });

export async function fetchCurrentUser(): Promise<UserProfile> {
  const res = await apiFetch(`${API_BASE}/auth/me`, { headers: { 'Content-Type': 'application/json' } });
  if (!res.ok) {
    const err = new Error(res.status === 401 ? 'Unauthorized' : `Auth check failed (${res.status})`) as Error & { status?: number };
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export function logoutUser(): void {
  setAccessToken(null);
  fetch(`${API_BASE}/auth/logout`, { method: 'POST', credentials: 'include' }).catch(() => {});
}

// --- Admin, Gmail, Interviews, Action Plans, Saved Jobs & Alerts ---

export const fetchAdminUsers = (): Promise<AdminUser[]> =>
  apiJson('/admin/users', { errorMessage: 'Failed to load admin user list' });

export const fetchAdminMetrics = (): Promise<PlatformMetrics> =>
  apiJson('/admin/metrics', { errorMessage: 'Failed to load admin metrics' });

export const updateAdminUser = (userId: number, updates: { is_active?: boolean; is_admin?: boolean }): Promise<AdminUser> =>
  apiJson(`/admin/users/${userId}`, { method: 'PATCH', body: updates, errorMessage: 'Failed to update user' });

export const deactivateAdminUser = (userId: number): Promise<void> =>
  apiVoid(`/admin/users/${userId}`, 'DELETE', 'Failed to deactivate user');

export async function fetchGoogleLoginUrl(): Promise<string> {
  const data = await apiJson<{ authorization_url: string }>('/auth/google/login', { errorMessage: 'Failed to get Google login URL' });
  return data.authorization_url;
}

export const dispatchApplicationEmail = (
  appId: string,
  params: { recipient_email?: string; subject?: string; body_text?: string; mode: 'draft' | 'send' | 'review'; review_id?: string }
): Promise<any> => apiJson(`/applications/${appId}/send-email`, { method: 'POST', body: params, errorMessage: 'Failed to dispatch application email' });

export const prepareInterview = (
  appId: string,
  roundType = 'HR_SCREEN',
  language: 'en' | 'ka' = 'en',
  forceRefresh = false
): Promise<InterviewBrief> =>
  apiJson(`/applications/${appId}/prepare-interview`, {
    method: 'POST',
    body: { round_type: roundType, language, force_refresh: forceRefresh },
    errorMessage: 'Failed to generate interview intelligence',
  });

export async function downloadInterviewCheatSheetPdf(
  appId: string,
  roundType = 'HR_SCREEN',
  language: 'en' | 'ka' = 'en'
): Promise<void> {
  const res = await apiFetch(
    `${API_BASE}/applications/${encodeURIComponent(appId)}/interview-cheat-sheet.pdf?round_type=${encodeURIComponent(roundType)}&language=${encodeURIComponent(language)}`
  );
  if (!res.ok) throw new Error('Failed to download 1-page Interview Cheat Sheet PDF');
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `Interview_CheatSheet_${appId}_${roundType}.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const fetchApplicationInterviews = (appId: string): Promise<any[]> =>
  apiJson(`/applications/${appId}/interviews`, { fallbackValue: [] });

export const updateInterviewNotes = (appId: string, roundId: number, notes: string, status?: string): Promise<any> =>
  apiJson(`/applications/${appId}/interviews/${roundId}`, {
    method: 'PATCH',
    body: { candidate_notes: notes, status },
    errorMessage: 'Failed to save interview notes',
  });

export const fetchActionPlans = (): Promise<SkillActionPlan[]> =>
  apiJson('/action-plans', { errorMessage: 'Failed to load action plans' });

export const generateActionPlans = (language: 'en' | 'ka' = 'en'): Promise<SkillActionPlan[]> =>
  apiJson('/profile/generate-action-plan', {
    method: 'POST',
    body: { language },
    errorMessage: 'Failed to generate action plans',
  });

export const addSkillToActionPlan = (
  skillName: string,
  targetRole = 'Specialist'
): Promise<SkillActionPlan> =>
  apiJson('/action-plans/add-skill', {
    method: 'POST',
    body: { skill_name: skillName, target_role: targetRole },
    errorMessage: 'Failed to add skill to Action Plan',
  });

export const completeAndVerifyActionPlan = (planId: number): Promise<SkillActionPlan> =>
  apiJson(`/action-plans/${planId}/complete-and-verify`, {
    method: 'POST',
    errorMessage: 'Failed to mark action plan completed and verify skill',
  });

export const triggerSavedSearchDigest = (params?: {
  channels?: string[];
  telegram_chat_id?: string;
  min_score?: number;
  include_all_vacancies?: boolean;
  language?: 'en' | 'ka';
  dry_run?: boolean;
}): Promise<{
  status: string;
  digest: {
    digest_date?: string;
    mode?: string;
    searches_evaluated: number;
    total_matches: number;
    previously_sent_skipped?: number;
    groups: unknown[];
    yesterday_reminders?: unknown[];
  };
  preview_text?: string;
  delivery: Record<string, unknown>;
}> =>
  apiJson('/saved-searches/send-digest', {
    method: 'POST',
    body: params || { channels: ['in_app', 'email', 'telegram'], include_all_vacancies: true, min_score: 55, language: 'en', dry_run: false },
    errorMessage: 'Failed to dispatch saved-search digest',
  });

export interface DigestSettingsPayload {
  channels: string[];
  min_score: number;
  language: 'en' | 'ka';
  telegram_chat_id?: string | null;
  telegram_configured?: boolean;
  schedule_time?: string;
  timezone?: string;
}

export const fetchDigestSettings = (): Promise<DigestSettingsPayload> =>
  apiJson('/saved-searches/digest-settings', {
    errorMessage: 'Failed to load digest settings',
  });

export const updateDigestSettings = (payload: {
  channels?: string[];
  min_score?: number;
  language?: 'en' | 'ka';
  telegram_chat_id?: string | null;
}): Promise<DigestSettingsPayload> =>
  apiJson('/saved-searches/digest-settings', {
    method: 'PUT',
    body: payload,
    errorMessage: 'Failed to save digest settings',
  });

export const fetchDigestScheduleStatus = (): Promise<{
  enabled: boolean;
  schedule_time: string;
  timezone: string;
  last_digest_date?: string | null;
  total_unique_vacancies_sent: number;
  telegram_configured: boolean;
  telegram_default_chat_id_set: boolean;
}> =>
  apiJson('/saved-searches/digest-schedule', {
    errorMessage: 'Failed to load daily digest schedule',
  });

export const syncGmailStatusSuggestions = (): Promise<{
  gmail_connected: boolean;
  messages_scanned: number;
  suggestions: Array<{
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
  }>;
}> =>
  apiJson('/applications/gmail/sync-suggestions', {
    method: 'POST',
    body: {},
    errorMessage: 'Failed to scan Gmail replies',
  });

export const applyStatusSuggestion = (
  appId: string,
  suggestedStatus: string,
  reason = ''
): Promise<{ status: string; application_id: string; previous_status: string; new_status: string }> =>
  apiJson(`/applications/${encodeURIComponent(appId)}/apply-status-suggestion`, {
    method: 'POST',
    body: { suggested_status: suggestedStatus, reason },
    errorMessage: 'Failed to update application stage',
  });

export const createFollowUpDraft = (
  appId: string,
  params?: { days_since_applied?: number; language?: 'en' | 'ka'; save_to_gmail?: boolean }
): Promise<{
  application_id: string;
  recipient_email: string;
  subject: string;
  body_text: string;
  gmail_compose_url: string;
  gmail_draft_saved?: boolean;
}> =>
  apiJson(`/applications/${encodeURIComponent(appId)}/follow-up-draft`, {
    method: 'POST',
    body: params || { days_since_applied: 5, language: 'en', save_to_gmail: false },
    errorMessage: 'Failed to prepare follow-up email draft',
  });

export const toggleMilestone = (planId: number, milestoneIndex: number): Promise<SkillActionPlan> =>
  apiJson(`/action-plans/${planId}/milestones/${milestoneIndex}`, { method: 'PATCH', errorMessage: 'Failed to toggle milestone' });

export const deleteActionPlan = (planId: number): Promise<void> =>
  apiVoid(`/action-plans/${planId}`, 'DELETE', 'Failed to delete action plan');

export const saveJob = (jobId: number, notes = ''): Promise<{ status: string; saved_id: number; job_posting_id: number }> =>
  apiJson(`/jobs/${jobId}/save`, { method: 'POST', body: { notes }, errorMessage: 'Failed to bookmark job' });

export const unsaveJob = (jobId: number): Promise<{ status: string; job_posting_id: number }> =>
  apiJson(`/jobs/${jobId}/save`, { method: 'DELETE', errorMessage: 'Failed to remove job bookmark' });

export const fetchSavedJobs = (): Promise<{ items: Array<{ saved_id: number; notes: string; saved_at: string; job: DbJobPosting }> }> =>
  apiJson('/jobs/saved');

export const submitJobFeedback = (
  jobId: number,
  action: 'dismiss' | 'irrelevant' | 'restore',
  reason?: string,
  note?: string
): Promise<{ status: string; job_id: number; is_ignored: boolean; reason?: string | null }> =>
  apiJson(`/jobs/${jobId}/feedback`, {
    method: 'POST',
    body: { action, reason, note },
    errorMessage: 'Failed to save job feedback',
  });

export async function fetchSavedSearches(): Promise<SavedSearchItem[]> {
  const data = await apiJson<SavedSearchItem[] | { items?: SavedSearchItem[] }>('/saved-searches', { fallbackValue: [] });
  return Array.isArray(data) ? data : data?.items || [];
}

export async function fetchNotifications(): Promise<NotificationItem[]> {
  const data = await apiJson<NotificationItem[]>('/notifications', { fallbackValue: [] });
  return Array.isArray(data) ? data : [];
}

export const markNotificationRead = (notifId: number): Promise<void> => apiVoid(`/notifications/${notifId}/read`, 'PATCH');

export const createSavedSearch = (name: string, filters: Record<string, any>, notify_on_new = true): Promise<any> =>
  apiJson('/saved-searches', { method: 'POST', body: { name, filters, notify_on_new }, errorMessage: 'Failed to save search preset' });

export const deleteSavedSearch = (searchId: number): Promise<void> => apiVoid(`/saved-searches/${searchId}`, 'DELETE');

// --- Candidate Analytics, Admin AI Observability, CV Studio & B2B Hub ---

export const fetchCandidateAnalytics = (): Promise<CandidateAnalyticsResponse> =>
  apiJson('/analytics/candidate', { errorMessage: 'Failed to load candidate dashboard analytics' });

export const fetchAdminAiMetrics = (): Promise<AIMetricsResponse> =>
  apiJson('/admin/ai-metrics', { errorMessage: 'Failed to load AI telemetry metrics' });

export const fetchCvVersions = (): Promise<{ items: CVVersionItem[] }> =>
  apiJson('/cv-versions', { fallbackValue: { items: [] } });

export const createCvVersion = (payload: {
  title: string;
  target_company?: string;
  target_role?: string;
  edition?: string;
  language?: string;
  blank?: boolean;
  structured_json?: Record<string, any>;
  cover_letter?: string;
  motivational_letter?: string;
}): Promise<CVVersionItem> => apiJson('/cv-versions', { method: 'POST', body: payload, errorMessage: 'Failed to save CV version' });

export const duplicateCvVersion = (versionId: number): Promise<CVVersionItem> =>
  apiJson(`/cv-versions/${versionId}/duplicate`, { method: 'POST', errorMessage: 'Failed to duplicate CV version' });

export const patchCvVersion = (
  versionId: number,
  payload: {
    title?: string;
    target_company?: string;
    target_role?: string;
    language?: string;
    structured_json?: Record<string, any>;
    cover_letter?: string;
    motivational_letter?: string;
  }
): Promise<CVVersionItem> =>
  apiJson(`/cv-versions/${versionId}`, { method: 'PATCH', body: payload, errorMessage: 'Failed to update & re-render CV version' });

export const deleteCvVersion = (versionId: number): Promise<void> =>
  apiVoid(`/cv-versions/${versionId}`, 'DELETE', 'Failed to delete CV version');

export const aiOptimizeCvVersion = (
  versionId: number,
  payload: {
    target_role?: string;
    target_company?: string;
    job_description?: string;
    language?: 'en' | 'ka';
    structured_json?: Record<string, any>;
  }
): Promise<{
  version: CVVersionItem;
  changes_summary: string[];
  engine: string;
}> =>
  apiJson(`/cv-versions/${versionId}/ai-optimize`, {
    method: 'POST',
    body: payload,
    errorMessage: 'Failed to AI-optimize CV version',
  });

export const submitMockInterviewAnswer = (
  appId: string,
  roundId: number,
  questionId: number,
  answerText: string,
  language: 'en' | 'ka' = 'en'
): Promise<{
  evaluation: import('../types').MockAnswerEvaluation;
  mock_progress: NonNullable<InterviewBrief['mock_progress']>;
}> =>
  apiJson(`/applications/${encodeURIComponent(appId)}/interviews/${roundId}/mock-answer`, {
    method: 'POST',
    body: { question_id: questionId, answer_text: answerText, language },
    errorMessage: 'Failed to evaluate mock interview answer',
  });

export const deleteInterviewRound = (appId: string, roundId: number): Promise<void> =>
  apiVoid(`/applications/${encodeURIComponent(appId)}/interviews/${roundId}`, 'DELETE', 'Failed to delete interview session');

export const calculateB2BTax = (payload: {
  amount: number;
  currency: 'USD' | 'EUR' | 'GBP' | 'GEL';
  billing_period: 'monthly' | 'hourly' | 'annual';
  hours_per_month?: number;
  custom_fx_to_gel?: number;
  include_pension_for_labor?: boolean;
  transfer_fee_pct?: number;
  ytd_revenue_gel?: number;
}): Promise<B2BTaxCalculatorResponse> =>
  apiJson('/b2b/tax-calculator', { method: 'POST', body: payload, errorMessage: 'Failed to calculate B2B take-home pay' });

export const fetchTimezoneMatrix = (workStartGet = 11, workEndGet = 19): Promise<TimezoneMatrixResponse> =>
  apiJson(`/b2b/timezone-matrix?work_start_get=${workStartGet}&work_end_get=${workEndGet}`, {
    errorMessage: 'Failed to load timezone overlap matrix',
  });

export const generateB2BProposal = (payload: {
  target_role: string;
  target_company: string;
  client_region: string;
  contract_rate?: string;
  requirements_snippet?: string;
  language: 'en' | 'ka';
}): Promise<B2BProposalResponse> =>
  apiJson('/b2b/proposal', { method: 'POST', body: payload, errorMessage: 'Failed to generate B2B proposal' });

export const fetchB2BFxRates = (): Promise<B2BFxRatesResponse> =>
  apiJson('/b2b/fx-rates', { errorMessage: 'Failed to fetch GEL exchange rates' });

export const generateB2BInvoice = (payload: {
  client_name: string;
  client_address?: string;
  service_description: string;
  amount: number;
  currency: 'USD' | 'EUR' | 'GBP' | 'GEL';
  invoice_number?: string;
  payment_method: string;
  iban_or_account?: string;
  language: 'en' | 'ka';
}): Promise<B2BInvoiceResponse> =>
  apiJson('/b2b/invoice-preview', { method: 'POST', body: payload, errorMessage: 'Failed to generate B2B invoice' });

// --- Hiring Lifecycle: Assessments, Contacts CRM, Offers, Weekly OS, Telegram, ATS Match & LinkedIn ---

export const fetchApplicationAssessments = (
  appId: string
): Promise<import('../types').AssessmentTaskItem[]> =>
  apiJson(`/applications/${encodeURIComponent(appId)}/assessments`, { fallbackValue: [] });

export const createAssessmentTask = (
  appId: string,
  payload: { title: string; brief_text: string; deadline_at?: string; language?: 'en' | 'ka' }
): Promise<import('../types').AssessmentTaskItem> =>
  apiJson(`/applications/${encodeURIComponent(appId)}/assessments`, {
    method: 'POST',
    body: payload,
    errorMessage: 'Failed to create assessment workspace',
  });

export const updateAssessmentTask = (
  appId: string,
  taskId: number,
  payload: {
    status?: string;
    submission_notes?: string;
    deadline_at?: string;
    checklist_json?: Array<{ item: string; done?: boolean; hours?: number }>;
  }
): Promise<import('../types').AssessmentTaskItem> =>
  apiJson(`/applications/${encodeURIComponent(appId)}/assessments/${taskId}`, {
    method: 'PATCH',
    body: payload,
    errorMessage: 'Failed to update assessment task',
  });

export const reviewAssessmentDraft = (
  appId: string,
  taskId: number,
  draftNotes: string,
  language: 'en' | 'ka' = 'en'
): Promise<{
  readiness_score: number;
  strengths: string[];
  gaps: string[];
  improvements: string[];
  submission_checklist?: string[];
}> =>
  apiJson(`/applications/${encodeURIComponent(appId)}/assessments/${taskId}/review`, {
    method: 'POST',
    body: { draft_notes: draftNotes, language },
    errorMessage: 'Failed to review assessment draft',
  });

export const syncAssessmentCalendar = (
  appId: string,
  taskId: number,
  timeZone?: string
): Promise<{ message?: string; html_link?: string; google_calendar_template_url?: string }> => {
  const tz = timeZone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Tbilisi';
  return apiJson(
    `/applications/${encodeURIComponent(appId)}/assessments/${taskId}/calendar-sync?time_zone=${encodeURIComponent(tz)}`,
    {
      method: 'POST',
      body: {},
      errorMessage: 'Failed to sync assessment deadline to Google Calendar',
    }
  );
};

export const fetchNetworkingContacts = (): Promise<import('../types').NetworkingContactItem[]> =>
  apiJson('/contacts', { fallbackValue: [] });

export const createNetworkingContact = (payload: {
  company: string;
  name: string;
  role_title?: string;
  linkedin_url?: string;
  email?: string;
  contact_type?: 'RECRUITER' | 'HIRING_MANAGER' | 'REFERRAL' | 'ALUMNI';
  application_id?: number | null;
  notes?: string;
}): Promise<import('../types').NetworkingContactItem> =>
  apiJson('/contacts', { method: 'POST', body: payload, errorMessage: 'Failed to save contact' });

export const updateNetworkingContact = (
  contactId: number,
  payload: Partial<import('../types').NetworkingContactItem>
): Promise<import('../types').NetworkingContactItem> =>
  apiJson(`/contacts/${contactId}`, { method: 'PATCH', body: payload, errorMessage: 'Failed to update contact' });

export const deleteNetworkingContact = (contactId: number): Promise<void> =>
  apiVoid(`/contacts/${contactId}`, 'DELETE', 'Failed to delete contact');

export const generateContactOutreach = (payload: {
  contact_name: string;
  contact_role?: string;
  company: string;
  target_role?: string;
  message_type?: 'linkedin_connection_note' | 'hiring_manager_dm' | 'referral_request' | 'post_interview_thank_you' | 'five_day_followup';
  language?: 'en' | 'ka';
}): Promise<{
  subject: string;
  body: string;
  message_type: string;
  language: string;
}> =>
  apiJson('/contacts/generate-outreach', {
    method: 'POST',
    body: payload,
    errorMessage: 'Failed to generate outreach message',
  });

export const compareOffers = (
  offers: import('../types').OfferCompareItemInput[]
): Promise<import('../types').OfferCompareResponse> =>
  apiJson('/applications/offer-compare', {
    method: 'POST',
    body: { offers },
    errorMessage: 'Failed to compare offers',
  });

export const createRejectionFeedbackDraft = (
  appId: string,
  payload: { rejection_stage?: string; rejection_reason?: string; language?: 'en' | 'ka' }
): Promise<{ subject: string; body_text: string; gmail_compose_url: string; recipient_email: string }> =>
  apiJson(`/applications/${encodeURIComponent(appId)}/rejection-feedback-draft`, {
    method: 'POST',
    body: payload,
    errorMessage: 'Failed to generate rejection feedback email',
  });

export const createOfferCounterDraft = (
  appId: string,
  payload: { offered_salary?: string; target_salary?: string; currency?: string; language?: 'en' | 'ka'; key_leverage?: string }
): Promise<{ subject: string; body_text: string; gmail_compose_url: string; recipient_email: string }> =>
  apiJson(`/applications/${encodeURIComponent(appId)}/offer-counter-draft`, {
    method: 'POST',
    body: payload,
    errorMessage: 'Failed to generate offer counter-proposal draft',
  });

export const fetchWeeklyOS = (): Promise<import('../types').WeeklyOSResponse> =>
  apiJson('/applications/weekly-os', { errorMessage: 'Failed to load Weekly Job-Search OS metrics' });

export const updateWeeklyGoals = (goals: {
  tailored_applications: number;
  recruiter_outreaches: number;
  mock_answers: number;
  skill_milestones: number;
}): Promise<{ status: string; weekly_goals: typeof goals }> =>
  apiJson('/applications/weekly-os/goals', {
    method: 'PUT',
    body: goals,
    errorMessage: 'Failed to save weekly goals',
  });

export const fetchTelegramStatus = (): Promise<import('../types').TelegramStatusResponse> =>
  apiJson('/notifications/telegram/status', {
    fallbackValue: { bot_configured: false, connected: false, telegram_chat_id: null, telegram_min_score: 80 },
  });

export const connectTelegramAlerts = (
  telegram_chat_id: string,
  telegram_min_score = 80,
  preferred_language: 'en' | 'ka' = 'en'
): Promise<{ status: string; bot_configured: boolean; telegram_chat_id: string; telegram_min_score: number }> =>
  apiJson('/notifications/telegram/connect', {
    method: 'POST',
    body: { telegram_chat_id, telegram_min_score, preferred_language },
    errorMessage: 'Failed to save Telegram alert settings',
  });

export const sendTelegramTestAlert = (): Promise<{ sent?: boolean; status?: string; detail?: string }> =>
  apiJson('/notifications/telegram/test', {
    method: 'POST',
    body: {},
    errorMessage: 'Failed to send Telegram test alert',
  });

export const scoreCvVersionMatch = (
  versionId: number,
  payload: { job_id?: number; job_title?: string; job_description?: string; structured_json?: Record<string, any> }
): Promise<import('../types').CVMatchScoreResponse> =>
  apiJson(`/cv-versions/${versionId}/match-score`, {
    method: 'POST',
    body: payload,
    errorMessage: 'Failed to score CV match against JD',
  });

export const fetchCvAbAnalytics = (): Promise<import('../types').CVABAnalyticsResponse> =>
  apiJson('/cv-versions/analytics/ab', {
    fallbackValue: { variants: [], best_performing: null, total_tracked_applications: 0 },
  });

export const optimizeLinkedInProfile = (
  target_role = '',
  language: 'en' | 'ka' = 'en'
): Promise<import('../types').LinkedInOptimizeResponse> =>
  apiJson('/profile/optimize-linkedin', {
    method: 'POST',
    body: { target_role, language },
    errorMessage: 'Failed to optimize LinkedIn profile',
  });

export async function exportLinkedInOptimization(
  optimization: import('../types').LinkedInOptimizeResponse,
  format: 'md' | 'docx' = 'md'
): Promise<void> {
  const res = await apiFetch(`${API_BASE}/profile/optimize-linkedin/export`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
    body: JSON.stringify({ format, optimization }),
  });
  if (!res.ok) {
    throw new ApiError(await readErrorDetail(res, 'Failed to export LinkedIn optimization'), res.status);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `LinkedIn_Optimization_${optimization.language || 'en'}.${format}`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

export interface LinkedInBooleanQueryItem {
  remote_b2b?: boolean;
  id: string;
  strategy?: 'georgia_local' | 'eu_emea_remote' | 'us_global_b2b' | 'part_time_freelance' | string;
  label: string;
  region: string;
  geo_id: string;
  employment_types: string[];
  f_jt: string;
  f_wt: string;
  experience_filter: string;
  experience_label: string;
  boolean_query: string;
  search_url: string;
  guest_api_url: string;
}

export interface XRayQueryItem {
  remote_b2b?: boolean;
  id: string;
  strategy?: 'georgia_local' | 'eu_emea_remote' | 'us_global_b2b' | 'part_time_freelance' | string;
  label: string;
  xray_query: string;
  search_url: string;
}

export interface LinkedInBooleanQueriesResponse {
  requires_profile: boolean;
  target_role: string;
  detected_industry?: string;
  queries: LinkedInBooleanQueryItem[];
  xray_queries?: XRayQueryItem[];
  georgian_portal_urls?: Array<{ portal: string; url: string }>;
  message?: string;
}

export const fetchLinkedInBooleanQueries = (family = 'profile'): Promise<LinkedInBooleanQueriesResponse> =>
  apiJson('/jobs/linkedin-boolean-queries?family=' + encodeURIComponent(family), {
    fallbackValue: { requires_profile: true, target_role: '', queries: [], xray_queries: [], georgian_portal_urls: [] },
  });
