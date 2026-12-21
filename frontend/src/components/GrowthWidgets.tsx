import React, { useEffect, useMemo, useState } from 'react';
import {
  Target,
  TrendingUp,
  AlertTriangle,
  Sparkles,
  Copy,
  Check,
  Send,
  Bell,
  BarChart3,
  CheckCircle2,
  XCircle,
  Save,
} from 'lucide-react';
import {
  apiJson,
  connectTelegramAlerts,
  exportLinkedInOptimization,
  fetchCvAbAnalytics,
  fetchTelegramStatus,
  fetchWeeklyOS,
  optimizeLinkedInProfile,
  scoreCvVersionMatch,
  sendTelegramTestAlert,
  updateWeeklyGoals,
} from '../services/api';
import {
  CVABAnalyticsResponse,
  CVMatchScoreResponse,
  LinkedInOptimizeResponse,
  TelegramStatusResponse,
  WeeklyOSResponse,
} from '../types';
import { useLanguage } from '../contexts/LanguageContext';

const FUNNEL_STAGE_FALLBACK_KEYS: Record<string, string> = {
  Applied: 'APPLIED',
  'HR Screening': 'HR_SCREEN',
  'Assessment / Case': 'ASSESSMENT',
  'Technical / Role': 'TECH_INTERVIEW',
  'Technical / Role Interview': 'TECH_INTERVIEW',
  'Final Round': 'FINAL_INTERVIEW',
  'Cultural Fit / Final Round': 'FINAL_INTERVIEW',
  Offer: 'OFFER',
};

const BOTTLENECK_STAGE_FALLBACK_KEYS: Record<string, string> = {
  'Discovery & Tailoring': 'discovery_tailoring',
  'Applied → HR Screening': 'applied_to_hr',
  'Interview → Offer': 'interview_to_offer',
  'Healthy Pipeline': 'healthy_pipeline',
};

const IT_TECH_ROLE_RE =
  /\b(qa|sdet|quality assurance|software|developer|engineer|devops|sre|frontend|backend|fullstack|full[- ]stack|data scientist|data engineer|ml|machine learning|ai engineer|cybersecurity|cloud|sysadmin|system administrator|it support|product manager|scrum|python|typescript|react|java|golang|kubernetes)\b/i;

export const WeeklyMomentumFunnelWidget: React.FC<{ onGoTracker?: () => void }> = ({ onGoTracker }) => {
  const { t } = useLanguage();
  const [data, setData] = useState<WeeklyOSResponse | null>(null);
  const [editing, setEditing] = useState(false);
  const [goals, setGoals] = useState({
    tailored_applications: 5,
    recruiter_outreaches: 5,
    mock_answers: 5,
    skill_milestones: 5,
  });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    fetchWeeklyOS()
      .then((res) => {
        setData(res);
        const mapped: Record<string, number> = {};
        for (const g of res.weekly_goals || []) mapped[g.key] = g.target;
        setGoals({
          tailored_applications: mapped.tailored_applications || 5,
          recruiter_outreaches: mapped.recruiter_outreaches || 5,
          mock_answers: mapped.mock_answers || 5,
          skill_milestones: mapped.skill_milestones || 5,
        });
      })
      .catch(() => setData(null));
  }, []);

  if (!data) return null;

  const pct = Math.min(100, Math.max(0, data.overall_momentum_pct || 0));
  const circumference = 2 * Math.PI * 36;
  const strokeDashoffset = circumference - (pct / 100) * circumference;
  const maxFunnel = Math.max(1, ...(data.funnel || []).map((s) => s.count));

  const handleSaveGoals = async () => {
    setSaving(true);
    try {
      await updateWeeklyGoals(goals);
      const refreshed = await fetchWeeklyOS();
      setData(refreshed);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div className="p-5 rounded-2xl bg-slate-900/90 border border-slate-800 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-bold text-white">
            <Target className="w-4 h-4 text-emerald-400" />
            <span>{t('dashboard.weeklyTitle')}</span>
          </div>
          <button
            type="button"
            onClick={() => setEditing((v) => !v)}
            className="text-[11px] font-semibold text-cyan-400 hover:text-cyan-300"
          >
            {editing ? t('weekly.cancel') : t('weekly.editTargets')}
          </button>
        </div>

        <div className="flex items-center gap-5">
          <div className="relative w-24 h-24 flex-shrink-0">
            <svg className="w-24 h-24 -rotate-90" viewBox="0 0 88 88">
              <circle cx="44" cy="44" r="36" stroke="#1e293b" strokeWidth="8" fill="none" />
              <circle
                cx="44"
                cy="44"
                r="36"
                stroke="#10b981"
                strokeWidth="8"
                fill="none"
                strokeLinecap="round"
                strokeDasharray={circumference}
                strokeDashoffset={strokeDashoffset}
              />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-lg font-extrabold text-white">{pct}%</span>
              <span className="text-[9px] uppercase text-slate-400">{t('weekly.weeklyLabel')}</span>
            </div>
          </div>

          <div className="flex-1 grid grid-cols-2 gap-2 text-xs">
            {(data.weekly_goals || []).map((g) => (
              <div key={g.key} className="p-2.5 rounded-xl bg-slate-950 border border-slate-800">
                <div className="text-slate-400 text-[10px] uppercase truncate">
                  {t(`weekly.${g.key}`, g.label)}
                </div>
                <div className="text-white font-bold">
                  {g.current} / {g.target}
                </div>
              </div>
            ))}
          </div>
        </div>

        {editing && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2 border-t border-slate-800 text-xs">
            {(
              [
                ['tailored_applications', t('weekly.tailored_applications')],
                ['recruiter_outreaches', t('weekly.recruiter_outreaches')],
                ['mock_answers', t('weekly.mock_answers')],
                ['skill_milestones', t('weekly.skill_milestones')],
              ] as const
            ).map(([k, lbl]) => (
              <label key={k} className="space-y-1">
                <span className="text-[10px] text-slate-400 uppercase">{lbl}</span>
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={goals[k]}
                  onChange={(e) => setGoals((prev) => ({ ...prev, [k]: Number(e.target.value) || 1 }))}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-white"
                />
              </label>
            ))}
            <div className="col-span-full flex justify-end">
              <button
                type="button"
                disabled={saving}
                onClick={handleSaveGoals}
                className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white font-semibold"
              >
                <Save className="w-3.5 h-3.5" /> {t('weekly.saveTargets')}
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="p-5 rounded-2xl bg-slate-900/90 border border-slate-800 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-bold text-white">
            <TrendingUp className="w-4 h-4 text-cyan-400" />
            <span>{t('dashboard.funnelTitle')}</span>
          </div>
          {onGoTracker && (
            <button type="button" onClick={onGoTracker} className="text-[11px] font-semibold text-emerald-400 hover:underline">
              {t('dashboard.openTracker')} →
            </button>
          )}
        </div>
        <div className="space-y-2 text-xs">
          {(data.funnel || []).map((step) => {
            const barPct = Math.round((step.count / maxFunnel) * 100);
            const stageKey = step.stage_key || FUNNEL_STAGE_FALLBACK_KEYS[step.stage] || '';
            const stageLabel = stageKey ? t(`funnel.${stageKey}`, step.stage) : step.stage;
            return (
              <div key={step.stage} className="space-y-1">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-slate-300">{stageLabel}</span>
                  <span className="font-mono text-slate-400">
                    {step.count} ({barPct}%)
                  </span>
                </div>
                <div className="w-full h-2 rounded-full bg-slate-950 overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-emerald-600 to-cyan-500 rounded-full"
                    style={{ width: `${Math.max(step.count > 0 ? 6 : 0, Math.min(100, barPct))}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
        {data.bottleneck && (() => {
          const bKey = data.bottleneck.key || BOTTLENECK_STAGE_FALLBACK_KEYS[data.bottleneck.stage] || '';
          const bStage = bKey ? t(`funnel.bottleneck.${bKey}.stage`, data.bottleneck.stage) : data.bottleneck.stage;
          const bMsg = bKey ? t(`funnel.bottleneck.${bKey}.msg`, data.bottleneck.message) : data.bottleneck.message;
          return (
            <div className="pt-2 border-t border-slate-800 text-[11px] text-amber-200 flex items-start gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5 text-amber-400 flex-shrink-0 mt-0.5" />
              <span>
                <strong>{bStage}:</strong> {bMsg}
              </span>
            </div>
          );
        })()}
      </div>
    </div>
  );
};

export const LinkedInAndTelegramPanel: React.FC<{ defaultRole?: string }> = ({ defaultRole = '' }) => {
  const { lang, t } = useLanguage();
  const isKa = lang === 'ka';
  const [targetRole, setTargetRole] = useState(defaultRole);
  const detectedItProfile = IT_TECH_ROLE_RE.test(targetRole || defaultRole);
  const [userPinnedLang, setUserPinnedLang] = useState(false);
  const [optLang, setOptLang] = useState<'en' | 'ka'>(detectedItProfile ? 'en' : lang);
  const [optRes, setOptRes] = useState<LinkedInOptimizeResponse | null>(null);
  const [optBusy, setOptBusy] = useState(false);
  const [optError, setOptError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const [tgStatus, setTgStatus] = useState<TelegramStatusResponse | null>(null);
  const [chatId, setChatId] = useState('');
  const [minScore, setMinScore] = useState(80);
  const [tgNotice, setTgNotice] = useState('');
  const [tgBusy, setTgBusy] = useState(false);

  const isItProfile = Boolean(optRes?.is_it_profile ?? detectedItProfile);

  useEffect(() => {
    if (!userPinnedLang) {
      setOptLang(detectedItProfile ? 'en' : lang);
    }
  }, [lang, detectedItProfile, userPinnedLang]);

  useEffect(() => {
    if (defaultRole && !targetRole) setTargetRole(defaultRole);
  }, [defaultRole]);

  useEffect(() => {
    fetchTelegramStatus()
      .then((st) => {
        setTgStatus(st);
        setChatId(st.telegram_chat_id || '');
        setMinScore(st.telegram_min_score || 80);
      })
      .catch(() => {});
  }, []);

  const copyText = (key: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 2000);
  };

  const handleOptimize = async () => {
    setOptBusy(true);
    setOptError(null);
    try {
      setOptRes(await optimizeLinkedInProfile(targetRole, optLang));
    } catch (error) {
      const e = error instanceof Error ? error : null;
      setOptError(e?.message || (isKa ? 'LinkedIn ოპტიმიზაცია ვერ შესრულდა.' : 'Failed to optimize LinkedIn profile'));
    } finally {
      setOptBusy(false);
    }
  };

  const handleSaveTelegram = async () => {
    setTgBusy(true);
    setTgNotice('');
    try {
      const res = await connectTelegramAlerts(chatId.trim(), minScore, lang);
      setTgStatus({
        bot_configured: res.bot_configured,
        connected: Boolean(res.telegram_chat_id),
        telegram_chat_id: res.telegram_chat_id,
        telegram_min_score: res.telegram_min_score,
      });
      setTgNotice('Telegram alerts connected!');
    } catch (error) {
      const e = error instanceof Error ? error : null;
      setTgNotice(e?.message || 'Failed to save Telegram settings');
    } finally {
      setTgBusy(false);
    }
  };

  const handleTestTelegram = async () => {
    setTgBusy(true);
    setTgNotice('');
    try {
      const res = await sendTelegramTestAlert();
      setTgNotice(res.sent || res.status === 'sent' ? 'Test alert sent to your Telegram!' : res.detail || 'Not sent');
    } catch (error) {
      const e = error instanceof Error ? error : null;
      setTgNotice(e?.message || 'Failed to send Telegram test');
    } finally {
      setTgBusy(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-4">
      {/* LinkedIn Profile Optimizer */}
      <div className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-3 text-xs">
        <div className="flex items-center justify-between gap-2">
          <div className="font-bold text-white text-sm flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-cyan-400" />
            <span>{t('profile.linkedinTitle')}</span>
          </div>
          <div className="flex bg-slate-950 border border-slate-800 rounded-lg p-0.5 text-[11px] font-bold">
            <button
              type="button"
              onClick={() => {
                setUserPinnedLang(true);
                setOptLang('en');
              }}
              className={`px-2 py-0.5 rounded ${optLang === 'en' ? 'bg-emerald-700 text-white' : 'text-slate-400'}`}
            >
              EN
            </button>
            <button
              type="button"
              onClick={() => {
                setUserPinnedLang(true);
                setOptLang('ka');
              }}
              className={`px-2 py-0.5 rounded ${optLang === 'ka' ? 'bg-emerald-700 text-white' : 'text-slate-400'}`}
            >
              ქარ
            </button>
          </div>
        </div>
        {isItProfile && (
          <div className="px-3 py-1.5 rounded-lg bg-cyan-950/40 border border-cyan-800/60 text-[11px] text-cyan-200">
            {t('profile.linkedinItHint')}
          </div>
        )}
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            value={targetRole}
            onChange={(e) => setTargetRole(e.target.value)}
            placeholder={
              isKa
                ? 'სამიზნე LinkedIn პოზიცია (მაგ: გაყიდვების მენეჯერი, QA Engineer)'
                : 'Target LinkedIn role (e.g. Sales Manager, Junior Analyst, QA Engineer)'
            }
            className="flex-1 bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
          />
          <button
            type="button"
            disabled={optBusy}
            onClick={handleOptimize}
            className="px-3.5 py-2 rounded-lg bg-cyan-700 hover:bg-cyan-600 text-white font-semibold disabled:opacity-50 whitespace-nowrap"
          >
            {optBusy ? (isKa ? 'გენერირდება...' : 'Generating...') : t('profile.linkedinBtn')}
          </button>
        </div>
        {optError && (
          <div className="p-2.5 rounded-lg bg-rose-950/40 border border-rose-800/60 text-[11px] text-rose-300">
            {optError}
          </div>
        )}

        {optRes && (
          <div className="space-y-4 pt-2">
            {/* Export Buttons */}
            <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800">
              <span className="text-[10px] font-bold uppercase text-cyan-300">
                {isKa ? 'ბაზარზე მორგებული LinkedIn სათაურები (4 მიმართულება)' : 'Market-Tailored Recruiter Headlines (Georgia + Remote EU/US B2B)'}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void exportLinkedInOptimization(optRes, 'md')}
                  className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 text-[10px] font-semibold border border-slate-700"
                >
                  {isKa ? 'ექსპორტი .MD' : 'Export .MD'}
                </button>
                <button
                  type="button"
                  onClick={() => void exportLinkedInOptimization(optRes, 'docx')}
                  className="px-2.5 py-1 rounded-lg bg-emerald-800/80 hover:bg-emerald-700 text-white text-[10px] font-semibold border border-emerald-600/60"
                >
                  {isKa ? 'ექსპორტი .DOCX' : 'Export .DOCX'}
                </button>
              </div>
            </div>

            <div className="space-y-1.5">
              {(optRes.headlines_by_angle && Object.keys(optRes.headlines_by_angle).length > 0
                ? Object.entries(optRes.headlines_by_angle)
                : optRes.headlines.map((h, i) => [`angle_${i + 1}`, h] as [string, string])
              ).map(([angleKey, h], i) => {
                const angleLabels: Record<string, string> = {
                  local_georgia: isKa ? '🇬🇪 თბილისი / საქართველო' : '🇬🇪 Tbilisi / Georgia Local',
                  remote_eu_emea: isKa ? '🇪🇺 დისტანციური EU / EMEA' : '🇪🇺 Remote EU / EMEA',
                  remote_us_global_b2b: isKa ? '🌍 US / Global B2B კონტრაქტორი' : '🌍 Remote US / Global B2B',
                  part_time_or_pivot: isKa ? '⏱ ნახევარი განაკვეთი / Pivot' : '⏱ Part-Time / Advisory / Pivot',
                  direct_role: isKa ? 'პირდაპირი როლი' : 'Direct Role',
                  graduate_pivot: isKa ? 'აკადემიური / Pivot' : 'Graduate / Pivot',
                  international_remote: isKa ? 'საერთაშორისო დისტანციური' : 'International Remote',
                };
                return (
                  <div key={`${angleKey}-${i}`} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-semibold text-sky-300">
                        {angleLabels[angleKey] || `Option ${i + 1}`}
                      </span>
                      <button type="button" onClick={() => copyText(`hl-${i}`, h)} className="text-cyan-400 flex items-center gap-1 text-[10px] font-semibold">
                        {copiedKey === `hl-${i}` ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                        <span>{copiedKey === `hl-${i}` ? (isKa ? 'დაკოპირდა' : 'Copied') : (isKa ? 'კოპირება' : 'Copy')}</span>
                      </button>
                    </div>
                    <div className="text-slate-200">{h}</div>
                  </div>
                );
              })}
            </div>

            <div className="p-3 rounded-lg bg-slate-950 border border-slate-800 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-bold uppercase text-emerald-300">
                  {isKa ? 'About / შეჯამების სექცია' : 'About Section (Grounded + Remote B2B Ready)'}
                </span>
                <button type="button" onClick={() => copyText('about', optRes.about_section)} className="text-emerald-400 flex items-center gap-1 text-[10px] font-semibold">
                  {copiedKey === 'about' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copiedKey === 'about' ? (isKa ? 'დაკოპირდა' : 'Copied') : (isKa ? 'კოპირება' : 'Copy')}</span>
                </button>
              </div>
              <p className="text-slate-300 leading-relaxed whitespace-pre-wrap">{optRes.about_section}</p>
            </div>

            {/* Experience Bullet Upgrades */}
            {optRes.experience_bullet_upgrades && optRes.experience_bullet_upgrades.length > 0 && (
              <div className="space-y-2">
                <div className="text-[10px] font-bold uppercase text-amber-300">
                  {isKa ? 'გამოცდილების პუნქტების გაძლიერება (ფაქტებზე დაფუძნებული)' : 'Experience Bullet Upgrades (Zero Fabricated Metrics)'}
                </div>
                {optRes.experience_bullet_upgrades.map((exp, idx) => {
                  const joined = exp.upgraded_bullets.map((b) => `• ${b}`).join('\n');
                  return (
                    <div key={`${exp.company}-${idx}`} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-white">
                          {exp.role} <span className="text-slate-400">@ {exp.company}</span>
                        </span>
                        <button type="button" onClick={() => copyText(`exp-${idx}`, joined)} className="text-amber-300 flex items-center gap-1 text-[10px] font-semibold">
                          {copiedKey === `exp-${idx}` ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                          <span>{copiedKey === `exp-${idx}` ? (isKa ? 'დაკოპირდა' : 'Copied') : (isKa ? 'კოპირება' : 'Copy')}</span>
                        </button>
                      </div>
                      <ul className="list-disc pl-4 space-y-1 text-[11px] text-slate-300">
                        {exp.upgraded_bullets.map((b, bi) => (
                          <li key={bi}>{b}</li>
                        ))}
                      </ul>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Top Skills & Keyword Gap List */}
            {(optRes.top_15_skills.length > 0 || optRes.skills_gap_list) && (
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800 space-y-2">
                <div className="text-[10px] font-bold uppercase text-cyan-300">
                  {isKa ? 'ტოპ 15 უნარი და საკვანძო სიტყვების პრიორიტეტები' : 'Top 15 Skills & Keyword Priorities'}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {optRes.top_15_skills.map((s) => (
                    <span key={s} className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-200 text-[11px]">
                      {s}
                    </span>
                  ))}
                </div>
                {optRes.skills_gap_list?.priority_to_pin && optRes.skills_gap_list.priority_to_pin.length > 0 && (
                  <div className="text-[11px] text-emerald-300">
                    <strong>{isKa ? 'პინად დასამაგრებელი ტოპ-3:' : 'Pin Top 3 on LinkedIn:'}</strong>{' '}
                    {optRes.skills_gap_list.priority_to_pin.join(' · ')}
                  </div>
                )}
                {optRes.skills_gap_list?.recommended_keywords_to_highlight && optRes.skills_gap_list.recommended_keywords_to_highlight.length > 0 && (
                  <div className="text-[11px] text-amber-200">
                    <strong>{isKa ? 'საძიებო საკვანძო სიტყვები:' : 'Recommended Search Keywords:'}</strong>{' '}
                    {optRes.skills_gap_list.recommended_keywords_to_highlight.join(' · ')}
                  </div>
                )}
              </div>
            )}

            {/* Profile Visibility & Open-to-Work Checklist */}
            {optRes.visibility_checklist && optRes.visibility_checklist.length > 0 && (
              <div className="p-3 rounded-lg bg-slate-950 border border-emerald-900/60 space-y-2">
                <div className="text-[10px] font-bold uppercase text-emerald-300">
                  {isKa ? 'პროფილის ხილვადობის და Open-to-Work ჩეკლისტი' : 'Profile Visibility & Open-to-Work Checklist'}
                </div>
                <div className="space-y-1.5">
                  {optRes.visibility_checklist.map((item, ci) => (
                    <div key={ci} className="text-[11px] text-slate-300">
                      <span className="font-semibold text-white">✓ {item.title}</span>
                      <span className="text-slate-400"> — {item.detail}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Telegram Instant Alerts */}
      <div className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-3 text-xs">
        <div className="flex items-center justify-between">
          <div className="font-bold text-white text-sm flex items-center gap-2">
            <Bell className="w-4 h-4 text-emerald-400" />
            <span>{t('profile.telegramTitle')}</span>
          </div>
          <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${tgStatus?.connected ? 'bg-emerald-950 text-emerald-300 border-emerald-700' : 'bg-slate-950 text-slate-400 border-slate-700'}`}>
            {tgStatus?.connected ? (isKa ? 'დაკავშირებულია' : 'Connected') : (isKa ? 'არ არის დაკავშირებული' : 'Not Connected')}
          </span>
        </div>
        <p className="text-slate-400">
          {isKa
            ? 'მიიღეთ Telegram შეტყობინებები ახალი მაღალი თავსებადობის ვაკანსიებისა და ინტერვიუების შესახებ (პორტალის, B2B/დისტანციური სტატუსის და უნარების მითითებით).'
            : 'Receive instant Telegram alerts with source portal, Remote/B2B tag, match %, matched/missing skills, and direct apply links.'}
        </p>
        {tgStatus && !tgStatus.bot_configured && (
          <div className="p-2.5 rounded-lg bg-amber-950/40 border border-amber-700/60 text-[11px] text-amber-200 space-y-1">
            <div className="font-semibold">
              {isKa ? 'Telegram ბოტი ჯერ არ არის კონფიგურირებული (.env):' : 'Telegram bot token not configured yet:'}
            </div>
            <div>
              TELEGRAM_BOT_TOKEN · TELEGRAM_WEBHOOK_SECRET
            </div>
          </div>
        )}
        <div className="flex gap-3 flex-wrap items-center">
          <button type="button" className="bg-slate-800 rounded-lg px-3 py-2 text-sm" disabled={tgBusy || !tgStatus?.bot_configured}
            onClick={async () => {
              setTgBusy(true);
              try {
                if (chatId) {
                  await apiJson('/notifications/telegram/link', {method:'DELETE'});
                  setChatId(''); setTgNotice('');
                  setTgStatus(await fetchTelegramStatus());
                } else {
                  const link = await apiJson<{command:string}>('/notifications/telegram/link', {method:'POST'});
                  setTgNotice((isKa ? 'გაუგზავნეთ ბოტს 10 წუთში ' : 'Send privately to your bot within 10 minutes and check status. ') + link.command);
                }
              } catch (err) { setTgNotice(err instanceof Error ? err.message : 'Request failed'); }
              finally { setTgBusy(false); }
            }}>{chatId ? (isKa ? 'კავშირის გაუქმება' : 'Unlink Telegram') : (isKa ? 'ერთჯერადი კოდი' : 'Get one-time code')}</button>
          <button type="button" className="text-teal-300 text-sm" onClick={async () => {
            try {
              const st = await fetchTelegramStatus();
              setTgStatus(st); setChatId(st.telegram_chat_id || '');
              if (st.connected) setTgNotice(isKa ? 'დაკავშირებულია' : 'Connected');
            } catch { setTgNotice('Request failed'); }
          }}>{isKa ? 'სტატუსის შემოწმება' : 'Check status'}</button>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <label className="space-y-1">
            <span className="text-[10px] uppercase text-slate-400 font-semibold">
              {isKa ? `მინ. თავსებადობა (${minScore}%)` : `Min Match Score (${minScore}%)`}
            </span>
            <input
              type="range"
              min={50}
              max={95}
              step={5}
              value={minScore}
              onChange={(e) => setMinScore(Number(e.target.value))}
              className="w-full mt-2 accent-emerald-500"
            />
          </label>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={tgBusy || !chatId}
            onClick={handleSaveTelegram}
            className="px-3.5 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white font-semibold"
          >
            {isKa ? 'Telegram პარამეტრების შენახვა' : 'Save Telegram Settings'}
          </button>
          <button
            type="button"
            disabled={tgBusy || !chatId.trim()}
            onClick={handleTestTelegram}
            className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold flex items-center gap-1 disabled:opacity-50"
          >
            <Send className="w-3.5 h-3.5" /> {isKa ? 'ტესტის გაგზავნა' : 'Send Test'}
          </button>
        </div>
        {tgNotice && <div className="text-emerald-300 text-sm break-all select-all">{tgNotice}</div>}
      </div>
    </div>
  );
};

export const CVLiveMatchAndABPanel: React.FC<{
  versionId?: number | null;
  jobTitle?: string;
  jobDescription?: string;
  liveText: string;
  onSelectVersion?: (versionId: number) => void;
}> = ({ versionId, jobTitle = '', jobDescription = '', liveText, onSelectVersion }) => {
  const { lang, t } = useLanguage();
  const isKa = lang === 'ka';
  const [backendScore, setBackendScore] = useState<CVMatchScoreResponse | null>(null);
  const [abData, setAbData] = useState<CVABAnalyticsResponse | null>(null);
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    fetchCvAbAnalytics().then(setAbData).catch(() => setAbData(null));
  }, []);

  // Instant client-side keyword heatmap while typing
  const instantKeywords = useMemo(() => {
    const raw = `${jobTitle} ${jobDescription}`.trim();
    if (!raw) return [];
    const tokens = Array.from(
      new Set(
        (raw.match(/[A-Za-z][A-Za-z0-9+#.-]{2,20}|[ა-ჰ]{4,24}/g) || [])
          .map((w) => w.trim())
          .filter((w) => !['with', 'that', 'this', 'from', 'your', 'will', 'have', 'role', 'team', 'work', 'experience'].includes(w.toLowerCase()))
      )
    ).slice(0, 14);
    const cvLow = liveText.toLowerCase();
    return tokens.map((kw) => ({ keyword: kw, matched: cvLow.includes(kw.toLowerCase()) }));
  }, [jobTitle, jobDescription, liveText]);

  const instantPct = useMemo(() => {
    if (!instantKeywords.length) return null;
    const hits = instantKeywords.filter((k) => k.matched).length;
    return Math.round((hits / instantKeywords.length) * 100);
  }, [instantKeywords]);

  const runServerScore = async () => {
    if (!versionId) return;
    setChecking(true);
    try {
      const res = await scoreCvVersionMatch(versionId, {
        job_title: jobTitle,
        job_description: jobDescription,
      });
      setBackendScore(res);
    } finally {
      setChecking(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 text-xs">
      {/* Live ATS Match & Keyword Heatmap */}
      <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="font-bold text-cyan-300 flex items-center gap-1.5">
            <Target className="w-4 h-4" /> {t('cv.liveMatch')}
          </span>
          <div className="flex items-center gap-2">
            {(backendScore || instantPct !== null) && (
              <span className="font-mono font-bold text-emerald-300">
                {backendScore ? `${backendScore.match_score}/100` : `${instantPct}% live`}
              </span>
            )}
            {versionId && (
              <button
                type="button"
                disabled={checking}
                onClick={runServerScore}
                className="px-2.5 py-1 rounded-lg bg-cyan-800 hover:bg-cyan-700 text-white text-[11px] font-semibold"
              >
                {checking ? '...' : isKa ? 'დეტალური ATS შეფასება' : 'Deep ATS Score'}
              </button>
            )}
          </div>
        </div>
        {(backendScore?.heatmap || instantKeywords).length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {(backendScore?.heatmap || instantKeywords).map((item) => (
              <span
                key={item.keyword}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                  item.matched
                    ? 'bg-emerald-950/80 text-emerald-300 border-emerald-700'
                    : 'bg-rose-950/60 text-rose-300 border-rose-800'
                }`}
              >
                {item.matched ? <CheckCircle2 className="w-3 h-3" /> : <XCircle className="w-3 h-3" />}
                {item.keyword}
              </span>
            ))}
          </div>
        ) : (
          <p className="text-slate-400 text-[11px]">
            {isKa
              ? 'აირჩიეთ ვაკანსია ან ჩასვით აღწერა ზემოთ, რათა რედაქტირებისას საკვანძო სიტყვების დაფარვა ნახოთ.'
              : 'Select a vacancy or paste a Job Description above to see live keyword heatmap coverage as you edit.'}
          </p>
        )}
      </div>

      {/* CV A/B Callback Analytics */}
      <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="font-bold text-indigo-300 flex items-center gap-1.5">
            <BarChart3 className="w-4 h-4" /> {t('cv.abAnalytics')}
          </span>
          {abData?.best_performing && (
            <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-950 text-emerald-300 border border-emerald-700 font-bold">
              {isKa ? 'ლიდერი' : 'Top'}: {abData.best_performing.label} ({abData.best_performing.callback_rate_pct}%)
            </span>
          )}
        </div>
        {abData && abData.variants.length > 0 ? (
          <div className="space-y-1.5 max-h-32 overflow-y-auto pr-1">
            {abData.variants.slice(0, 6).map((v, idx) => {
              const clickable = Boolean(onSelectVersion && v.cv_version_id != null);
              const isSelected = v.cv_version_id != null && versionId === v.cv_version_id;
              return (
                <button
                  key={`${v.cv_version_id ?? v.label}-${idx}`}
                  type="button"
                  disabled={!clickable}
                  onClick={() => clickable && v.cv_version_id != null && onSelectVersion?.(v.cv_version_id)}
                  title={clickable ? t('cv.abClickHint') : v.label}
                  className={`w-full flex items-center justify-between text-[11px] px-2.5 py-1.5 rounded-lg border text-left transition-colors ${
                    isSelected
                      ? 'bg-emerald-950/60 border-emerald-500/70 text-white'
                      : clickable
                      ? 'bg-slate-900 border-slate-800 hover:border-indigo-500/70 hover:bg-slate-800/80 cursor-pointer'
                      : 'bg-slate-900 border-slate-800 cursor-default'
                  }`}
                >
                  <span className="text-slate-200 truncate max-w-[190px] font-medium">
                    {v.label}
                    {clickable && <span className="ml-1 text-[10px] text-indigo-400">↗</span>}
                  </span>
                  <span className="text-slate-400 font-mono">
                    {v.applications} {isKa ? 'განაცხ.' : 'apps'} ·{' '}
                    <strong className="text-emerald-300">{v.callback_rate_pct}%</strong>{' '}
                    {isKa ? 'გამოხმაურება' : 'callbacks'}
                  </span>
                </button>
              );
            })}
          </div>
        ) : (
          <p className="text-slate-400 text-[11px]">
            {isKa
              ? 'დააკავშირეთ CV ვერსიები გაგზავნილ განაცხადებთან, რათა ნახოთ რომელი ვერსია იღებს ყველაზე მეტ გამოხმაურებას.'
              : 'Link CV versions to tracked applications to measure which CV headline & edition earns the highest interview callback rate.'}
          </p>
        )}
      </div>
    </div>
  );
};
