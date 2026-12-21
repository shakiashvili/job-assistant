import React, { useState, useEffect, useRef } from 'react';
import {
  FileText,
  Download,
  UploadCloud,
  Trash2,
  Sparkles,
  Briefcase,
  ShieldCheck,
  UserCheck,
  Copy,
  Check,
  Languages,
} from 'lucide-react';
import {
  fetchMyCvs,
  uploadPersonalCv,
  deletePersonalCv,
  generateCvEdition,
  fetchScrapedJobs,
  fetchCvVersions,
  createCvVersion,
  duplicateCvVersion,
  patchCvVersion,
  deleteCvVersion,
  aiOptimizeCvVersion,
  downloadAuthorizedFile,
  exportCoverLetterFile,
  apiJson,
} from '../services/api';
import { DbJobPosting, CVVersionItem, BulletDiffItem, ATSParseReport } from '../types';
import { useLanguage } from '../contexts/LanguageContext';
import { CVLiveMatchAndABPanel } from './GrowthWidgets';

export const CVVariantManager: React.FC = () => {
  const { lang, t } = useLanguage();
  const [myCvs, setMyCvs] = useState<Array<{ filename: string; url: string; ext: string; size_kb: number }>>([]);
  const [uploading, setUploading] = useState(false);
  const [cvLanguageMode, setCvLanguageMode] = useState<'auto' | 'en' | 'ka'>('auto');
  const [studioMobileTab, setStudioMobileTab] = useState<'editor' | 'preview'>('editor');
  const [generatingKey, setGeneratingKey] = useState<string | null>(null);
  const [targetRole, setTargetRole] = useState('');
  const [targetCompany, setTargetCompany] = useState('');
  const [customJobUrl, setCustomJobUrl] = useState('');
  const [customJobDescription, setCustomJobDescription] = useState('');
  const [vacancySearch, setVacancySearch] = useState('');
  const [jobsList, setJobsList] = useState<DbJobPosting[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string>('');
  const [generatedOutput, setGeneratedOutput] = useState<{
    edition: string;
    title: string;
    company: string;
    subject: string;
    cover_letter: string;
    motivational_letter?: string;
    docx_filename: string;
    docx_url: string;
    pdf_filename: string;
    pdf_url: string;
    cv_version_id?: number | null;
    bullet_diffs?: BulletDiffItem[];
    ats_parse_report?: ATSParseReport;
    matched_skills?: string[];
    missing_skills?: string[];
    generation_mode?: string;
    fallback_reason?: string | null;
  } | null>(null);
  const [letterTab, setLetterTab] = useState<'cover' | 'motivational'>('cover');
  const [cvVersions, setCvVersions] = useState<CVVersionItem[]>([]);
  const [activeVersion, setActiveVersion] = useState<CVVersionItem | null>(null);
  const [editSummary, setEditSummary] = useState('');
  const [editHeadline, setEditHeadline] = useState('');
  const [editSkillsText, setEditSkillsText] = useState('');
  const [editWorkBulletsText, setEditWorkBulletsText] = useState('');
  const [editEducationText, setEditEducationText] = useState('');
  const [editProjectsText, setEditProjectsText] = useState('');
  const [editCertificationsText, setEditCertificationsText] = useState('');
  const [editLanguagesText, setEditLanguagesText] = useState('');
  const [draft, setDraft] = useState<{version_id: number; draft: string; matched: string[]; engine: string} | null>(null);
  const [drafting, setDrafting] = useState(false);
  const [letterError, setLetterError] = useState('');
  const [editCoverLetter, setEditCoverLetter] = useState('');
  const [editMotivationalLetter, setEditMotivationalLetter] = useState('');
  const [includeLettersForGeneric, setIncludeLettersForGeneric] = useState(false);
  const [exportingLetterFmt, setExportingLetterFmt] = useState<string | null>(null);
  const [compareVersionId, setCompareVersionId] = useState<number | null>(null);
  const [isSavingVersion, setIsSavingVersion] = useState(false);
  const [isOptimizingAi, setIsOptimizingAi] = useState(false);
  const [copiedLetter, setCopiedLetter] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [downloadBanner, setDownloadBanner] = useState<string | null>(null);
  const uploadRef = useRef<HTMLInputElement | null>(null);
  const outputRef = useRef<HTMLDivElement | null>(null);
  const letterPreviewRef = useRef<HTMLDivElement | null>(null);
  const activeVersionIdRef = useRef<number | null>(null);

  const selectedJobForLang = jobsList.find((j) => String(j.id) === selectedJobId);
  const autoDetectedVacancyLang: 'en' | 'ka' = (() => {
    const combined = `${targetRole || selectedJobForLang?.title || ''}\n${customJobDescription || selectedJobForLang?.description_raw || ''}`.trim();
    if ((selectedJobForLang?.portal || '').toLowerCase() === 'hr.gov.ge') return 'ka';
    if (!combined) return lang;
    const kaChars = (combined.match(/[\u10A0-\u10FF]/g) || []).length;
    const alphaChars = (combined.match(/[\u10A0-\u10FFA-Za-z]/g) || []).length;
    if (alphaChars === 0) return lang;
    return kaChars / alphaChars > 0.25 ? 'ka' : 'en';
  })();
  const cvLanguage: 'en' | 'ka' = cvLanguageMode === 'auto' ? autoDetectedVacancyLang : cvLanguageMode;

  useEffect(() => {
    loadInitial();
    const onProfileUpdated = () => {
      void loadInitial(true);
    };
    window.addEventListener('talentflow:profile-updated', onProfileUpdated);
    return () => window.removeEventListener('talentflow:profile-updated', onProfileUpdated);
  }, []);

  const syncEditorFromVersion = (ver: CVVersionItem | null) => {
    setActiveVersion(ver);
    activeVersionIdRef.current = ver?.id ?? null;
    if (!ver) return;
    const sec = ver.structured_json || {};
    setEditSummary(String(sec.summary || ''));
    setEditHeadline(String(sec.headline || ver.target_role || ''));
    const skillsList = Array.isArray(sec.skills) ? sec.skills : [];
    setEditSkillsText(skillsList.join(', '));
    const wh = Array.isArray(sec.work_history) ? sec.work_history : [];
    const formattedWork = wh
      .map((w: any) => {
        const dt = w.dates || [w.start_date, w.end_date].filter(Boolean).join(' – ');
        const hdr = `${w.role || ''} | ${w.company || ''} | ${dt}`.trim();
        const bulletArr = Array.isArray(w.highlights) ? w.highlights : (Array.isArray(w.bullets) ? w.bullets : []);
        const bullets = bulletArr.map((b: string) => `- ${b}`).join('\n');
        return bullets ? `${hdr}\n${bullets}` : hdr;
      })
      .join('\n\n');
    setEditWorkBulletsText(formattedWork);
    const eduArr = Array.isArray(sec.education) ? sec.education : [];
    const formattedEdu = eduArr
      .map((e: any) => {
        const mods = Array.isArray(e.modules) && e.modules.length > 0 ? e.modules.join(', ') : (e.field_of_study || '');
        return [e.degree || '', e.institution || '', e.faculty || '', e.dates || '', e.gpa || '', mods]
          .join(' | ')
          .replace(/(?:\s*\|\s*)+$/, '');
      })
      .filter(Boolean)
      .join('\n');
    setEditEducationText(formattedEdu);
    const projArr = Array.isArray(sec.projects) ? sec.projects : [];
    const formattedProj = projArr
      .map((p: any) => {
        const hdr = `${p.title || p.name || ''} | ${p.organization || ''} | ${p.dates || ''}`.trim();
        const pb = (Array.isArray(p.highlights) ? p.highlights : []).map((b: string) => `- ${b}`).join('\n');
        return pb ? `${hdr}\n${pb}` : hdr;
      })
      .filter(Boolean)
      .join('\n\n');
    setEditProjectsText(formattedProj);
    const certArr = Array.isArray(sec.certifications) ? sec.certifications : [];
    setEditCertificationsText(certArr.map((c: any) => String(c || '').trim()).filter(Boolean).join('\n'));
    setEditLanguagesText(String(sec.languages_line || ''));
    setEditCoverLetter(String(ver.cover_letter ?? sec.cover_letter ?? ''));
    setEditMotivationalLetter(String(ver.motivational_letter ?? sec.motivational_letter ?? ''));
  };

  const loadInitial = async (forceResyncEditor = false) => {
    const [cvs, firstPage, versionsRes] = await Promise.all([
      fetchMyCvs().catch(() => []),
      fetchScrapedJobs({ page: 1, limit: 25, min_score: 0 }).catch(() => ({ items: [], total: 0, page: 1, limit: 25, total_pages: 1 })),
      fetchCvVersions().catch(() => ({ items: [] as CVVersionItem[] })),
    ]);
    setMyCvs(cvs);
    const loadedVersions = versionsRes.items || [];
    setCvVersions(loadedVersions);
    if (loadedVersions.length > 0) {
      if (forceResyncEditor && activeVersionIdRef.current !== null) {
        const updatedActive = loadedVersions.find((v) => v.id === activeVersionIdRef.current) || loadedVersions[0];
        syncEditorFromVersion(updatedActive);
      } else if (!activeVersionIdRef.current) {
        syncEditorFromVersion(loadedVersions[0]);
      }
    }
    setJobsList(firstPage.items || []);
  };

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      void fetchScrapedJobs(
        {
          page: 1,
          limit: 25,
          min_score: 0,
          search: vacancySearch.trim() || undefined,
        },
        controller.signal
      )
        .then((res) => {
          if (!controller.signal.aborted) {
            setJobsList(res.items || []);
          }
        })
        .catch(() => {});
    }, 280);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [vacancySearch]);

  const triggerCrossOriginDownload = async (relativeOrFullUrl: string, filename: string): Promise<boolean> => {
    try {
      await downloadAuthorizedFile(relativeOrFullUrl, filename);
      return true;
    } catch (err: any) {
      setStatusError(err?.message ? `Direct download blocked (${err.message}). Use the download buttons below.` : 'Direct download failed. Use the download buttons below.');
      return false;
    }
  };

  const handleUploadFile = async (file: File) => {
    if (!file) return;
    setUploading(true);
    setStatusError(null);
    try {
      await uploadPersonalCv(file);
      const cvs = await fetchMyCvs();
      setMyCvs(cvs);
    } catch (err: any) {
      setStatusError(err.message || 'Failed to upload CV');
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteCv = async (filename: string) => {
    try {
      await deletePersonalCv(filename);
      setMyCvs((prev) => prev.filter((c) => c.filename !== filename));
    } catch (err: any) {
      setStatusError(err.message || 'Failed to remove CV');
    }
  };

  const handleSelectVacancy = (idStr: string) => {
    setSelectedJobId(idStr);
    const found = jobsList.find((j) => String(j.id) === idStr);
    if (found) {
      setTargetRole(found.title);
      setTargetCompany(found.company);
      setCustomJobUrl(found.url || '');
      setCustomJobDescription(found.description_raw || '');
      setCvLanguageMode('auto');
    }
  };

  const handleGenerate = async (edition: 'ats' | 'recruiter' | 'tailored') => {
    setGeneratingKey(edition);
    setStatusError(null);
    setDownloadBanner(null);
    try {
      const selectedJob = jobsList.find((j) => String(j.id) === selectedJobId);
      const shouldIncludeLetters = edition === 'tailored' ? true : includeLettersForGeneric;
      const res = await generateCvEdition({
        edition,
        target_role: edition === 'tailored' ? targetRole || selectedJob?.title : undefined,
        target_company: edition === 'tailored' ? targetCompany || selectedJob?.company : undefined,
        job_description: edition === 'tailored' ? (customJobDescription || selectedJob?.description_raw || '') : '',
        job_url: edition === 'tailored' ? (customJobUrl || selectedJob?.url || undefined) : undefined,
        cv_language: edition === 'tailored' && cvLanguageMode === 'auto' ? 'auto' : cvLanguage,
        include_letters: shouldIncludeLetters,
      });
      setGeneratedOutput({
        edition: res.edition,
        title: res.title,
        company: res.company,
        subject: res.subject,
        cover_letter: res.cover_letter || '',
        motivational_letter: res.motivational_letter || '',
        docx_filename: res.docx_filename,
        docx_url: res.docx_url,
        pdf_filename: res.pdf_filename,
        pdf_url: res.pdf_url,
        cv_version_id: res.cv_version_id,
        bullet_diffs: res.bullet_diffs || (res.cv_sections?.bullet_diffs as BulletDiffItem[] | undefined),
        ats_parse_report: res.ats_parse_report || (res.cv_sections?.ats_parse_report as ATSParseReport | undefined),
        matched_skills: res.matched_skills || [],
        missing_skills: res.missing_skills || [],
        generation_mode: res.generation_mode,
        fallback_reason: res.fallback_reason ?? null,
      });

      const versionsRes = await fetchCvVersions().catch(() => ({ items: [] as CVVersionItem[] }));
      const nextVersions = versionsRes.items || [];
      setCvVersions(nextVersions);
      const matched = nextVersions.find((v) => v.id === res.cv_version_id) || nextVersions[0] || null;
      if (matched) syncEditorFromVersion(matched);

      // Immediately attempt download of ready Word (.docx) file and notify user accurately
      const downloadedOk = await triggerCrossOriginDownload(res.docx_url, res.docx_filename);

      const warnings: string[] = [];
      if (res.url_fetch_warning) warnings.push(res.url_fetch_warning);
      if (res.persistence_status === 'partial_failure' && res.persistence_error) {
        warnings.push(`CV Studio history save warning: ${res.persistence_error}`);
      }
      if (warnings.length > 0) {
        setStatusError(warnings.join(' | '));
      }

      const hasLetters = Boolean((res.cover_letter || res.motivational_letter || '').trim());
      setDownloadBanner(
        hasLetters
          ? (downloadedOk
              ? `Downloaded ${res.docx_filename}! Your tailored Cover Letter & Motivational Letter are ready below (plus Word/PDF downloads).`
              : `Generated ${res.docx_filename}! Your tailored Cover Letter & Motivational Letter are ready below.`)
          : (downloadedOk
              ? `Downloaded ${res.docx_filename}! Both Word (.docx) and PDF links + Studio version are ready below.`
              : `Generated ${res.docx_filename}! Use the Word (.docx) or PDF download buttons below.`)
      );
      setTimeout(() => {
        (hasLetters ? letterPreviewRef.current || outputRef.current : outputRef.current)?.scrollIntoView({
          behavior: 'smooth',
          block: 'center',
        });
      }, 120);
    } catch (err: any) {
      setStatusError(err.message || 'Could not generate CV edition. Make sure CV / skills.md is uploaded.');
    } finally {
      setGeneratingKey(null);
    }
  };

  const handleExportLetter = async (letterText: string, fmt: 'docx' | 'pdf', titleHint?: string, companyHint?: string) => {
    const clean = (letterText || '').trim();
    if (!clean) return;
    setExportingLetterFmt(fmt);
    setStatusError(null);
    try {
      const exported = await exportCoverLetterFile({
        letter_text: clean,
        title: titleHint || generatedOutput?.title || activeVersion?.target_role || 'Cover Letter',
        company: companyHint || generatedOutput?.company || activeVersion?.target_company || '',
        format: fmt,
        cv_language: cvLanguage,
      });
      await triggerCrossOriginDownload(exported.url, exported.filename);
    } catch (err: any) {
      setStatusError(err?.message || `Failed to export cover letter as .${fmt}`);
    } finally {
      setExportingLetterFmt(null);
    }
  };

  const handleSaveVersionEdits = async () => {
    if (!activeVersion) return;
    setIsSavingVersion(true);
    setStatusError(null);
    try {
      const parsedSkills = editSkillsText
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      const blocks = editWorkBulletsText
        .split(/\n\s*\n/)
        .map((blk) => blk.trim())
        .filter(Boolean);
      const nextWork = blocks.map((blk) => {
        const lines = blk.split('\n');
        const hdrParts = (lines[0] || '').split('|').map((p) => p.trim());
        const bullets = lines
          .slice(1)
          .map((l) => l.replace(/^[-•*]\s*/, '').trim())
          .filter(Boolean);
        return {
          role: hdrParts[0] || '',
          company: hdrParts[1] || '',
          dates: hdrParts[2] || '',
          highlights: bullets,
          bullets,
        };
      });
      const nextEducation = editEducationText
        .split('\n')
        .map((ln) => ln.trim())
        .filter(Boolean)
        .map((ln) => {
          const p = ln.split('|').map((x) => x.trim());
          const mods = (p[5] || '')
            .split(',')
            .map((m) => m.trim())
            .filter(Boolean);
          return {
            degree: p[0] || '',
            institution: p[1] || '',
            faculty: p[2] || '',
            dates: p[3] || '',
            gpa: p[4] || '',
            modules: mods,
            field_of_study: mods.join(', '),
          };
        });
      const nextProjects = editProjectsText
        .split(/\n\s*\n/)
        .map((blk) => blk.trim())
        .filter(Boolean)
        .map((blk) => {
          const lines = blk.split('\n');
          const hdr = (lines[0] || '').split('|').map((x) => x.trim());
          const bullets = lines
            .slice(1)
            .map((l) => l.replace(/^[-•*]\s*/, '').trim())
            .filter(Boolean);
          return {
            title: hdr[0] || '',
            organization: hdr[1] || '',
            dates: hdr[2] || '',
            highlights: bullets,
          };
        });
      const nextCertifications = editCertificationsText
        .split('\n')
        .map((c) => c.trim())
        .filter(Boolean);

      const updated = await patchCvVersion(activeVersion.id, {
        target_role: editHeadline || activeVersion.target_role || '',
        language: cvLanguage,
        cover_letter: editCoverLetter,
        motivational_letter: editMotivationalLetter,
        structured_json: {
          ...(activeVersion.structured_json || {}),
          headline: editHeadline,
          summary: editSummary,
          skills: parsedSkills,
          work_history: nextWork.length > 0 ? nextWork : (activeVersion.structured_json?.work_history || []),
          education: nextEducation.length > 0 ? nextEducation : (activeVersion.structured_json?.education || []),
          projects: nextProjects.length > 0 ? nextProjects : (activeVersion.structured_json?.projects || []),
          certifications: nextCertifications,
          languages_line: editLanguagesText.trim() || activeVersion.structured_json?.languages_line || '',
        },
      });
      setCvVersions((prev) => prev.map((v) => (v.id === updated.id ? updated : v)));
      syncEditorFromVersion(updated);
      setDownloadBanner(`Re-rendered "${updated.title}" cleanly to PDF, Word (.docx), and HTML!`);
    } catch (err: any) {
      setStatusError(err.message || 'Failed to save CV Studio edits');
    } finally {
      setIsSavingVersion(false);
    }
  };

  const handleDeleteVersion = async (versionId: number) => {
    try {
      await deleteCvVersion(versionId);
      const remaining = cvVersions.filter((v) => v.id !== versionId);
      setCvVersions(remaining);
      if (activeVersion?.id === versionId) {
        syncEditorFromVersion(remaining[0] || null);
      }
      if (compareVersionId === versionId) setCompareVersionId(null);
    } catch (err: any) {
      setStatusError(err.message || 'Could not delete CV version');
    }
  };

  const handleCreateBlankCv = async () => {
    setIsSavingVersion(true);
    setStatusError(null);
    try {
      const created = await createCvVersion({
        title: cvLanguage === 'ka' ? 'ცარიელი CV (ქარ)' : `Blank CV (${cvLanguage.toUpperCase()})`,
        target_role: targetRole || (cvLanguage === 'ka' ? 'უსათაურო პოზიცია' : 'Untitled Role'),
        target_company: targetCompany || '',
        edition: 'minimalist',
        language: cvLanguage,
        blank: true,
      });
      setCvVersions((prev) => [created, ...prev]);
      syncEditorFromVersion(created);
      setDownloadBanner(
        cvLanguage === 'ka'
          ? `შეიქმნა ცარიელი CV „${created.title}“. შეავსეთ ველები ქვემოთ ან გამოიყენეთ „AI-ით გაუმჯობესება“.`
          : `Created blank CV "${created.title}". Fill your verified sections below and save or run AI Optimize CV.`
      );
    } catch (err: any) {
      setStatusError(err.message || 'Could not create blank CV');
    } finally {
      setIsSavingVersion(false);
    }
  };

  const handleAiOptimizeVersion = async () => {
    if (!activeVersion) return;
    setIsOptimizingAi(true);
    setStatusError(null);
    try {
      const parsedSkills = editSkillsText
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      const blocks = editWorkBulletsText
        .split(/\n\s*\n/)
        .map((blk) => blk.trim())
        .filter(Boolean);
      const nextWork = blocks.map((blk) => {
        const lines = blk.split('\n');
        const hdrParts = (lines[0] || '').split('|').map((p) => p.trim());
        const bullets = lines
          .slice(1)
          .map((l) => l.replace(/^[-•*]\s*/, '').trim())
          .filter(Boolean);
        return {
          role: hdrParts[0] || '',
          company: hdrParts[1] || '',
          dates: hdrParts[2] || '',
          highlights: bullets,
          bullets,
        };
      });
      const nextEducation = editEducationText
        .split('\n')
        .map((ln) => ln.trim())
        .filter(Boolean)
        .map((ln) => {
          const p = ln.split('|').map((x) => x.trim());
          const mods = (p[5] || '')
            .split(',')
            .map((m) => m.trim())
            .filter(Boolean);
          return {
            degree: p[0] || '',
            institution: p[1] || '',
            faculty: p[2] || '',
            dates: p[3] || '',
            gpa: p[4] || '',
            modules: mods,
            field_of_study: mods.join(', '),
          };
        });

      const res = await aiOptimizeCvVersion(activeVersion.id, {
        target_role: editHeadline || targetRole || activeVersion.target_role || undefined,
        target_company: targetCompany || activeVersion.target_company || undefined,
        job_description: customJobDescription || undefined,
        language: cvLanguage,
        structured_json: {
          ...(activeVersion.structured_json || {}),
          headline: editHeadline,
          summary: editSummary,
          skills: parsedSkills,
          work_history: nextWork.length > 0 ? nextWork : activeVersion.structured_json?.work_history || [],
          education: nextEducation.length > 0 ? nextEducation : activeVersion.structured_json?.education || [],
          languages_line: editLanguagesText.trim() || activeVersion.structured_json?.languages_line || '',
        },
      });
      setCvVersions((prev) => prev.map((v) => (v.id === res.version.id ? res.version : v)));
      syncEditorFromVersion(res.version);
      setEditCoverLetter(editCoverLetter);
      setEditMotivationalLetter(editMotivationalLetter);
      const summaryLine = (res.changes_summary || []).slice(0, 2).join(' · ');
      setDownloadBanner(
        cvLanguage === 'ka'
          ? `AI ოპტიმიზაცია დასრულდა (${res.engine}): ${summaryLine}`
          : `AI Optimization complete (${res.engine}): ${summaryLine}`
      );
    } catch (err: any) {
      setStatusError(err?.message || (cvLanguage === 'ka' ? 'AI ოპტიმიზაცია ვერ შესრულდა.' : 'Failed to AI-optimize CV'));
    } finally {
      setIsOptimizingAi(false);
    }
  };

  const handleDuplicateVersion = async (versionId: number) => {
    setIsSavingVersion(true);
    setStatusError(null);
    try {
      const cloned = await duplicateCvVersion(versionId);
      setCvVersions((prev) => [cloned, ...prev]);
      syncEditorFromVersion(cloned);
      setDownloadBanner(`Duplicated "${cloned.title}" (v${cloned.version_number}) with preserved cover & motivational letters.`);
    } catch (err: any) {
      setStatusError(err.message || 'Could not duplicate CV version');
    } finally {
      setIsSavingVersion(false);
    }
  };

  const copyCoverLetter = async () => {
    const activeText =
      letterTab === 'motivational'
        ? generatedOutput?.motivational_letter || ''
        : generatedOutput?.cover_letter || '';
    if (!activeText) return;
    try {
      await navigator.clipboard.writeText(activeText);
      setCopiedLetter(true);
      setTimeout(() => setCopiedLetter(false), 2500);
    } catch {
      setStatusError('Clipboard copy failed. Please select and copy the text manually.');
    }
  };

  const isKa = cvLanguage === 'ka';

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="bg-slate-900/90 border border-slate-800 p-6 rounded-2xl flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <FileText className="w-5 h-5 text-emerald-400" />
            {isKa ? 'ჩემი რეზიუმეები და მზა Word / PDF ვერსიები' : 'My CVs & Ready Word / PDF Editions'}
          </h2>
          <p className="text-sm text-slate-400 mt-1">
            {isKa ? (
              <>
                შექმენი, მოარგე და წარადგინე შენი პროფესიული რეზიუმე (<strong className="text-white">Word (.docx)</strong> — Sylfaen შრიფტით და{' '}
                <strong className="text-white">PDF</strong>) სპეციალურად <strong className="text-cyan-300">ATS სკანერებისთვის</strong>,{' '}
                <strong className="text-emerald-300">რეკრუტერებისთვის</strong> და <strong className="text-amber-300">კონკრეტული ვაკანსიებისთვის</strong>.
              </>
            ) : (
              <>
                Create, tailor, and present your personal resumes in clean <strong className="text-white">Word (.docx)</strong> and{' '}
                <strong className="text-white">PDF</strong> editions built specifically for <strong className="text-cyan-300">ATS</strong>,{' '}
                <strong className="text-emerald-300">Recruiters</strong>, and <strong className="text-amber-300">Specific Jobs</strong>.
              </>
            )}
          </p>
        </div>

        {/* Language Selector (Auto Vacancy Detection + Manual EN / KA Override) */}
        <div className="flex flex-wrap items-center gap-1.5 bg-slate-950 p-1.5 rounded-xl border border-slate-800 self-start sm:self-auto">
          <Languages className="w-4 h-4 text-slate-400 ml-1" />
          <button
            type="button"
            onClick={() => setCvLanguageMode('auto')}
            className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
              cvLanguageMode === 'auto' ? 'bg-cyan-700 text-white' : 'text-slate-400 hover:text-white'
            }`}
            title={t('cv.autoLangBadge')}
          >
            {lang === 'ka'
              ? `ავტო (${autoDetectedVacancyLang === 'ka' ? 'ქარ' : 'EN'})`
              : `Auto (${autoDetectedVacancyLang.toUpperCase()})`}
          </button>
          <button
            type="button"
            onClick={() => setCvLanguageMode('en')}
            className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
              cvLanguageMode === 'en' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            English
          </button>
          <button
            type="button"
            onClick={() => setCvLanguageMode('ka')}
            className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
              cvLanguageMode === 'ka' ? 'bg-emerald-700 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            ქართული
          </button>
        </div>
      </div>

      {statusError && (
        <div className="p-3 bg-rose-950/40 border border-rose-800 rounded-xl text-xs text-rose-300">
          {statusError}
        </div>
      )}

      {downloadBanner && generatedOutput && (
        <div className="p-4 bg-emerald-950/40 border border-emerald-700/60 rounded-xl text-xs text-emerald-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span>{downloadBanner}</span>
            {generatedOutput.generation_mode && (
              <span
                className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                  generatedOutput.generation_mode === 'llm'
                    ? 'bg-indigo-950/70 border-indigo-500/50 text-indigo-200'
                    : 'bg-amber-950/70 border-amber-500/50 text-amber-200'
                }`}
                title={generatedOutput.fallback_reason || undefined}
              >
                {generatedOutput.generation_mode === 'llm'
                  ? 'AI-Tailored'
                  : 'Verified Template Fallback'}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => triggerCrossOriginDownload(generatedOutput.docx_url, generatedOutput.docx_filename)}
              className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-semibold"
            >
              Download Word (.docx)
            </button>
            <button
              type="button"
              onClick={() => triggerCrossOriginDownload(generatedOutput.pdf_url, generatedOutput.pdf_filename)}
              className="px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-500 text-white font-semibold"
            >
              Download PDF
            </button>
          </div>
        </div>
      )}

      {/* 1. My Uploaded CVs */}
      <div className="bg-slate-900 border border-slate-800 p-6 rounded-2xl space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div>
            <h3 className="text-base font-bold text-white flex items-center gap-2">
              <UploadCloud className="w-4 h-4 text-emerald-400" />
              {isKa ? `ჩემი ატვირთული რეზიუმეები (${myCvs.length})` : `My Uploaded CVs (${myCvs.length})`}
            </h3>
            <p className="text-xs text-slate-400">
              {isKa
                ? <>შეინახე შენი ძირითადი Word (<code>.docx</code>) ან PDF რეზიუმეები უსაფრთხოდ პირად საცავში.</>
                : <>Keep your own master Word (<code>.docx</code>) or PDF resumes ready here (stored privately, never pushed to Git).</>}
            </p>
          </div>
          <input
            ref={uploadRef}
            type="file"
            accept=".pdf,.docx,.md,.txt"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleUploadFile(f);
            }}
          />
          <button
            type="button"
            onClick={() => uploadRef.current?.click()}
            disabled={uploading}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-500 text-white text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
          >
            <UploadCloud className="w-4 h-4" />
            <span>{uploading ? 'Uploading...' : 'Upload My CV (.docx / .pdf)'}</span>
          </button>
        </div>

        {myCvs.length === 0 ? (
          <div className="text-xs text-slate-400 border border-dashed border-slate-800 bg-slate-950/50 rounded-xl p-6 text-center">
            No personal CV uploaded yet. Click <strong>Upload My CV</strong> above to store your own <code>.docx</code> or <code>.pdf</code> file.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {myCvs.map((cv) => (
              <div
                key={cv.filename}
                className="p-4 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-800">
                      .{cv.ext}
                    </span>
                    <div className="text-xs font-semibold text-white truncate">{cv.filename}</div>
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">{cv.size_kb} KB</div>
                </div>
                <div className="flex items-center gap-1.5 flex-shrink-0">
                  <button
                    type="button"
                    onClick={() => triggerCrossOriginDownload(cv.url, cv.filename)}
                    className="p-2 rounded-lg bg-slate-900 hover:bg-emerald-700 text-slate-300 hover:text-white border border-slate-800 transition-colors"
                    title="Download CV"
                  >
                    <Download className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteCv(cv.filename)}
                    className="p-2 rounded-lg bg-slate-900 hover:bg-rose-700 text-slate-400 hover:text-white border border-slate-800 transition-colors"
                    title="Delete CV"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 2. Curated CV Editions (ATS, Recruiter, Job-Specific) */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {([
          {
            key: 'ats' as const,
            Icon: ShieldCheck,
            badge: isKa ? 'ATS ოპტიმიზებული' : 'ATS-Optimized',
            badgeCls: 'bg-cyan-950 text-cyan-300 border-cyan-800',
            title: isKa ? 'ATS-სკანერზე მორგებული სუფთა CV' : 'ATS-Parser Clean CV',
            desc: isKa
              ? 'ერთსვეტიანი სუფთა სტრუქტურა ცხრილების გარეშე, რათა Greenhouse, Lever და ვაკანსიის ATS სისტემებმა 100%-ით ამოიცნონ შენი უნარები.'
              : 'Strict single-column structure with zero tables or columns so Greenhouse, Lever, and portal ATS scanners extract 100% of your skills.',
            btnCls: 'bg-cyan-700 hover:bg-cyan-500',
            btnLabel: isKa ? 'ATS Word (.docx) + PDF შექმნა' : 'Build ATS Word (.docx) + PDF',
          },
          {
            key: 'recruiter' as const,
            Icon: UserCheck,
            badge: isKa ? 'რეკრუტერებისთვის' : 'For Recruiters',
            badgeCls: 'bg-emerald-950 text-emerald-300 border-emerald-800',
            title: isKa ? 'რეკრუტერის სწრაფი გადახედვის CV' : 'Recruiter Fast-Scan CV',
            desc: isKa
              ? 'გამოკვეთს მიღწევებს, ტექნიკურ სტეკს, პროექტებსა და პროფესიულ მიმოხილვას, რომ რეკრუტერმა 10 წამში დაინახოს შენი ძლიერი მხარეები.'
              : 'Highlights impact bullets, clear stack grouping, relevant projects, and executive summary crafted for 10-second recruiter review.',
            btnCls: 'bg-emerald-700 hover:bg-emerald-500',
            btnLabel: isKa ? 'რეკრუტერის Word (.docx) + PDF შექმნა' : 'Build Recruiter Word (.docx) + PDF',
          },
        ]).map(({ key, Icon, badge, badgeCls, title, desc, btnCls, btnLabel }) => (
          <div key={key} className="bg-slate-900 border border-slate-800 p-5 rounded-2xl flex flex-col justify-between space-y-4">
            <div className="space-y-2">
              <span className={`inline-flex items-center gap-1.5 text-[10px] font-bold uppercase px-2.5 py-1 rounded-full border ${badgeCls}`}>
                <Icon className="w-3.5 h-3.5" />
                {badge}
              </span>
              <h3 className="text-base font-bold text-white">{title}</h3>
              <p className="text-xs text-slate-400 leading-relaxed">{desc}</p>
            </div>
            <label className="flex items-center gap-2 text-[11px] text-slate-400 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={includeLettersForGeneric}
                onChange={(e) => setIncludeLettersForGeneric(e.target.checked)}
                className="rounded border-slate-700 bg-slate-950 text-emerald-500 focus:ring-emerald-500"
              />
              <span>{isKa ? 'სამოტივაციო წერილის დამატებაც' : 'Also generate Cover Letter (optional)'}</span>
            </label>
            <button
              type="button"
              onClick={() => handleGenerate(key)}
              disabled={generatingKey !== null}
              className={`w-full py-2.5 px-4 rounded-xl text-white text-xs font-semibold flex items-center justify-center gap-2 transition-colors disabled:opacity-50 ${btnCls}`}
            >
              <Sparkles className="w-4 h-4" />
              <span>{generatingKey === key ? (isKa ? 'Word და PDF იქმნება...' : 'Generating Word & PDF...') : btnLabel}</span>
            </button>
          </div>
        ))}

        {/* Card 3: Job-Specific Tailored */}
        <div className="bg-slate-900 border border-slate-800 p-5 rounded-2xl flex flex-col justify-between space-y-4">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase px-2.5 py-1 rounded-full bg-amber-950 text-amber-300 border border-amber-800">
                <Briefcase className="w-3.5 h-3.5" />
                {isKa ? 'კონკრეტული ვაკანსიისთვის' : 'For Specific Jobs'}
              </span>
              <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full bg-cyan-950/70 text-cyan-200 border border-cyan-800/70">
                <Languages className="w-3 h-3" />
                {cvLanguageMode === 'auto'
                  ? (lang === 'ka'
                      ? `ავტო-ენა: ${cvLanguage === 'ka' ? 'ქართული' : 'English'}`
                      : `Auto-Lang: ${cvLanguage === 'ka' ? 'Georgian' : 'English'}`)
                  : (cvLanguage === 'ka' ? 'ქართული' : 'English')}
              </span>
            </div>
            <h3 className="text-base font-bold text-white">
              {isKa ? 'ვაკანსიაზე მორგებული CV და სამოტივაციო წერილი' : 'Job-Tailored CV & Cover Letter'}
            </h3>
            {jobsList.length > 0 && (
              <div className="space-y-1.5">
                <input
                  type="text"
                  placeholder={`Filter ${jobsList.length} vacancies by title, company, or portal...`}
                  value={vacancySearch}
                  onChange={(e) => setVacancySearch(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-[11px] text-slate-200 focus:outline-none focus:border-amber-500"
                />
                <select
                  value={selectedJobId}
                  onChange={(e) => handleSelectVacancy(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-amber-500"
                >
                  <option value="">-- Optional: pick discovered vacancy --</option>
                  {jobsList
                    .filter((j) => {
                      const q = vacancySearch.trim().toLowerCase();
                      if (!q) return true;
                      return (
                        j.title.toLowerCase().includes(q) ||
                        j.company.toLowerCase().includes(q) ||
                        j.portal.toLowerCase().includes(q)
                      );
                    })
                    .map((j) => (
                      <option key={j.id} value={String(j.id)}>
                        {j.title} — {j.company} [{j.portal}] ({Math.round(j.suitability_score)}%)
                      </option>
                    ))}
                </select>
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <input
                type="text"
                placeholder="Role (e.g. Junior Analyst)"
                value={targetRole}
                onChange={(e) => setTargetRole(e.target.value)}
                className="bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-amber-500"
              />
              <input
                type="text"
                placeholder="Company (e.g. Employer)"
                value={targetCompany}
                onChange={(e) => setTargetCompany(e.target.value)}
                className="bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-amber-500"
              />
            </div>
            <input
              type="url"
              placeholder="Custom job URL (optional)"
              value={customJobUrl}
              onChange={(e) => setCustomJobUrl(e.target.value)}
              className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-[11px] text-slate-200 focus:outline-none focus:border-amber-500"
            />
            <textarea
              rows={2}
              placeholder="Paste custom job description (optional — tailors keywords automatically)"
              value={customJobDescription}
              onChange={(e) => setCustomJobDescription(e.target.value)}
              className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-[11px] text-slate-200 focus:outline-none focus:border-amber-500"
            />
          </div>
          <button
            type="button"
            onClick={() => handleGenerate('tailored')}
            disabled={generatingKey !== null}
            className="w-full py-2.5 px-4 rounded-xl bg-amber-700 hover:bg-amber-500 text-white text-xs font-semibold flex items-center justify-center gap-2 transition-colors disabled:opacity-50"
          >
            <Sparkles className="w-4 h-4" />
            <span>
              {generatingKey === 'tailored'
                ? isKa ? 'CV და სამოტივაციო წერილი იქმნება...' : 'Generating CV + Cover Letter...'
                : isKa ? 'ვაკანსიაზე მორგებული CV + სამოტივაციო წერილი' : 'Build Tailored CV + Cover Letter'}
            </span>
          </button>
        </div>
      </div>

      {/* 3. Output Download & Cover Letter Preview Card */}
      {generatedOutput && (
        <div ref={outputRef} className="bg-slate-900 border border-emerald-700/60 p-6 rounded-2xl space-y-4 shadow-xl">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-400">
                Ready for Application ({generatedOutput.edition.toUpperCase()})
              </span>
              <h3 className="text-base font-bold text-white">
                {generatedOutput.title} — {generatedOutput.company}
              </h3>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <button
                type="button"
                onClick={() => triggerCrossOriginDownload(generatedOutput.docx_url, generatedOutput.docx_filename)}
                className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-sm"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Download Word (.docx)</span>
              </button>
              <button
                type="button"
                onClick={() => triggerCrossOriginDownload(generatedOutput.pdf_url, generatedOutput.pdf_filename)}
                className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-semibold"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Download PDF</span>
              </button>
            </div>
          </div>

          {generatedOutput.generation_mode && generatedOutput.generation_mode !== 'llm' && (
            <div
              role="status"
              className="p-3 rounded-xl bg-amber-950/60 border border-amber-700/60 text-amber-200 text-xs leading-relaxed"
            >
              <strong>
                {isKa
                  ? 'AI ადაპტაცია დროებით მიუწვდომელია'
                  : 'AI Tailoring Temporarily Unavailable'}
              </strong>{' '}
              ({generatedOutput.fallback_reason || 'deterministic_fallback'}) —{' '}
              {isKa
                ? 'გამოყენებულია ნეიტრალური ლოკალური გენერატორი. სრული AI ადაპტაციისთვის გადაამოწმეთ GEMINI_API_KEY და მოდელის კონფიგურაცია.'
                : 'Neutral local generator was used. Verify GEMINI_API_KEY and model configuration to enable live AI rewriting.'}
            </div>
          )}

          {(generatedOutput.cover_letter || generatedOutput.motivational_letter) && (
          <div ref={letterPreviewRef} className="bg-slate-950 border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setLetterTab('cover')}
                  className={`px-3 py-1 rounded-lg text-xs font-semibold transition-colors ${
                    letterTab === 'cover'
                      ? 'bg-emerald-700 text-white'
                      : 'bg-slate-900 text-slate-400 hover:text-white border border-slate-800'
                  }`}
                >
                  Cover Letter (Email / ATS)
                </button>
                <button
                  type="button"
                  onClick={() => setLetterTab('motivational')}
                  className={`px-3 py-1 rounded-lg text-xs font-semibold transition-colors ${
                    letterTab === 'motivational'
                      ? 'bg-emerald-700 text-white'
                      : 'bg-slate-900 text-slate-400 hover:text-white border border-slate-800'
                  }`}
                >
                  Motivational Letter (Portal / DOU)
                </button>
              </div>
              <div className="flex items-center gap-1.5 flex-wrap">
                <button
                  type="button"
                  onClick={copyCoverLetter}
                  className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-xs text-slate-300 border border-slate-700"
                >
                  {copiedLetter ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copiedLetter ? 'Copied Letter!' : 'Copy Active Letter'}</span>
                </button>
                <button
                  type="button"
                  disabled={exportingLetterFmt !== null}
                  onClick={() =>
                    handleExportLetter(
                      letterTab === 'motivational'
                        ? generatedOutput.motivational_letter || generatedOutput.cover_letter
                        : generatedOutput.cover_letter,
                      'docx'
                    )
                  }
                  className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-blue-700 hover:bg-blue-600 text-xs text-white font-semibold disabled:opacity-50"
                >
                  <Download className="w-3 h-3" />
                  <span>{exportingLetterFmt === 'docx' ? 'Exporting...' : 'Letter .docx'}</span>
                </button>
                <button
                  type="button"
                  disabled={exportingLetterFmt !== null}
                  onClick={() =>
                    handleExportLetter(
                      letterTab === 'motivational'
                        ? generatedOutput.motivational_letter || generatedOutput.cover_letter
                        : generatedOutput.cover_letter,
                      'pdf'
                    )
                  }
                  className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 font-semibold disabled:opacity-50"
                >
                  <Download className="w-3 h-3" />
                  <span>{exportingLetterFmt === 'pdf' ? 'Exporting...' : 'Letter .pdf'}</span>
                </button>
              </div>
            </div>
            <div className="text-xs font-semibold text-slate-400">
              Email Subject: <code className="text-emerald-300">{generatedOutput.subject}</code>
            </div>
            <pre className="text-xs text-slate-300 whitespace-pre-wrap font-sans leading-relaxed pt-2 border-t border-slate-800">
              {letterTab === 'motivational'
                ? generatedOutput.motivational_letter || generatedOutput.cover_letter
                : generatedOutput.cover_letter}
            </pre>
          </div>
          )}

          {/* Honest Vacancy Alignment: Matched Verified Skills vs Missing Requirements (never fabricated) */}
          {((generatedOutput.matched_skills && generatedOutput.matched_skills.length > 0) ||
            (generatedOutput.missing_skills && generatedOutput.missing_skills.length > 0)) && (
            <div className="bg-slate-950 border border-slate-800 rounded-xl p-4 grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <div className="text-[11px] font-bold text-emerald-400 uppercase tracking-wider mb-1.5">
                  Verified Skills Emphasized ({generatedOutput.matched_skills?.length || 0})
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(generatedOutput.matched_skills || []).length > 0 ? (
                    (generatedOutput.matched_skills || []).slice(0, 12).map((s) => (
                      <span
                        key={s}
                        className="px-2 py-0.5 rounded-md bg-emerald-950/70 border border-emerald-800/60 text-[11px] text-emerald-200"
                      >
                        {s}
                      </span>
                    ))
                  ) : (
                    <span className="text-[11px] text-slate-500">General profile alignment used</span>
                  )}
                </div>
              </div>
              <div>
                <div className="text-[11px] font-bold text-amber-400 uppercase tracking-wider mb-1.5">
                  Missing Vacancy Requirements — Not Added ({generatedOutput.missing_skills?.length || 0})
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(generatedOutput.missing_skills || []).length > 0 ? (
                    (generatedOutput.missing_skills || []).slice(0, 12).map((s) => (
                      <span
                        key={s}
                        className="px-2 py-0.5 rounded-md bg-amber-950/50 border border-amber-800/60 text-[11px] text-amber-200"
                      >
                        {s}
                      </span>
                    ))
                  ) : (
                    <span className="text-[11px] text-emerald-400/90">No major requirement gaps detected</span>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* ATS PDF Parseability Report & Evidence-Linked Bullet Diffs */}
          {(generatedOutput.ats_parse_report || (generatedOutput.bullet_diffs && generatedOutput.bullet_diffs.length > 0)) && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {generatedOutput.ats_parse_report && (
                <div className="bg-slate-950 border border-slate-800 rounded-xl p-4 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-white flex items-center gap-1.5">
                      <ShieldCheck className="w-4 h-4 text-cyan-400" />
                      {generatedOutput.ats_parse_report.audit_label || 'PDF Text Extraction & Layout Check'}
                    </span>
                    <span
                      className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full ${
                        generatedOutput.ats_parse_report.status === 'PASS'
                          ? 'bg-emerald-950 text-emerald-300 border border-emerald-700'
                          : 'bg-amber-950 text-amber-300 border border-amber-700'
                      }`}
                    >
                      {generatedOutput.ats_parse_report.status} · {generatedOutput.ats_parse_report.score}/100
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-300 flex flex-wrap gap-3">
                    <span>Pages: <strong>{generatedOutput.ats_parse_report.page_count}</strong></span>
                    <span>Extracted Text: <strong>{generatedOutput.ats_parse_report.extracted_char_count} chars</strong></span>
                    <span>Name Match: <strong>{generatedOutput.ats_parse_report.candidate_name_present ? 'Yes' : 'No'}</strong></span>
                    <span>Contact Match: <strong>{generatedOutput.ats_parse_report.contact_present ? 'Yes' : 'No'}</strong></span>
                    <span>Single-Column Flow: <strong>{generatedOutput.ats_parse_report.layout_check_performed === false ? 'Unverified' : generatedOutput.ats_parse_report.single_column_layout_ok ? 'Yes' : 'Multi-Column'}</strong></span>
                    <span>Sections: <strong>{(generatedOutput.ats_parse_report.sections_detected || []).join(', ') || 'None'}</strong></span>
                  </div>
                  {generatedOutput.ats_parse_report.warnings && generatedOutput.ats_parse_report.warnings.length > 0 && (
                    <ul className="text-[11px] text-amber-300 list-disc pl-4 space-y-0.5">
                      {generatedOutput.ats_parse_report.warnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {generatedOutput.bullet_diffs && generatedOutput.bullet_diffs.length > 0 && (
                <div className="bg-slate-950 border border-slate-800 rounded-xl p-4 space-y-2 max-h-64 overflow-y-auto">
                  <div className="text-xs font-bold text-white">
                    Verified Evidence Bullet Diff ({generatedOutput.bullet_diffs.length})
                  </div>
                  <div className="space-y-2">
                    {generatedOutput.bullet_diffs.slice(0, 8).map((bd, idx) => (
                      <div key={`${bd.source_bullet_id}-${idx}`} className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 space-y-1 text-[11px]">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-cyan-300">
                            {bd.source_bullet_id}
                          </span>
                          <span className="text-[10px] uppercase font-semibold text-emerald-300">
                            {bd.action}
                          </span>
                        </div>
                        <div className="text-slate-400">
                          <span className="font-semibold text-slate-300">Source:</span> {bd.original_text}
                        </div>
                        {bd.tailored_text !== bd.original_text && (
                          <div className="text-emerald-200">
                            <span className="font-semibold">Tailored:</span> {bd.tailored_text}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* 4. Interactive CV Studio: Saved Versions, Inline Section Editor & Live HTML Preview */}
      <div className="bg-slate-900 border border-slate-800 p-6 rounded-2xl space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-bold text-white flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-emerald-400" />
              <span>{t('cv.studioTitle')} ({cvVersions.length})</span>
            </h3>
            <p className="text-xs text-slate-400">
              {isKa
                ? 'შექმენით ნულიდან, დააკოპირეთ, შეადარეთ ვერსიები, გააუმჯობესეთ AI-ით ან დაარედაქტირეთ სექციები ფაქტების გამოგონების გარეშე.'
                : 'Create from blank, duplicate, compare versions, run AI Optimize, or edit Summary, Skills, Work Bullets & Letters inline without fabricating experience.'}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleCreateBlankCv}
              disabled={isSavingVersion}
              className="px-3.5 py-2 rounded-xl bg-slate-950 hover:bg-slate-800 border border-emerald-700/60 text-emerald-300 text-xs font-semibold disabled:opacity-50"
            >
              {t('cv.newBlankBtn')}
            </button>
            {cvVersions.length >= 2 && activeVersion && (
              <select
                aria-label="Compare with saved CV version"
                value={compareVersionId ?? ''}
                onChange={(e) => setCompareVersionId(e.target.value ? Number(e.target.value) : null)}
                className="px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-200"
              >
                <option value="">Compare with version...</option>
                {cvVersions
                  .filter((v) => v.id !== activeVersion.id)
                  .map((v) => (
                    <option key={v.id} value={v.id}>
                      Compare vs: {v.title} (v{v.version_number})
                    </option>
                  ))}
              </select>
            )}
          </div>
        </div>

        {/* Side-by-Side Version Comparison */}
        {activeVersion && compareVersionId && (() => {
          const other = cvVersions.find((v) => v.id === compareVersionId);
          if (!other) return null;
          const activeSkills = new Set<string>(Array.isArray(activeVersion.structured_json?.skills) ? activeVersion.structured_json.skills : []);
          const otherSkills = new Set<string>(Array.isArray(other.structured_json?.skills) ? other.structured_json.skills : []);
          const addedSkills = Array.from(activeSkills).filter((s) => !otherSkills.has(s));
          const removedSkills = Array.from(otherSkills).filter((s) => !activeSkills.has(s));
          return (
            <div className="bg-slate-950 border border-cyan-800/60 rounded-xl p-4 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-bold text-cyan-300">
                  Version Comparison: {activeVersion.title} (v{activeVersion.version_number}) vs {other.title} (v{other.version_number})
                </span>
                <button type="button" onClick={() => setCompareVersionId(null)} className="text-slate-400 hover:text-white">
                  Close
                </button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1">
                  <div className="text-[10px] uppercase text-emerald-400 font-bold">Active Summary ({activeVersion.edition})</div>
                  <p className="text-slate-300">{String(activeVersion.structured_json?.summary || 'Empty')}</p>
                </div>
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1">
                  <div className="text-[10px] uppercase text-slate-400 font-bold">Compared Summary ({other.edition})</div>
                  <p className="text-slate-300">{String(other.structured_json?.summary || 'Empty')}</p>
                </div>
              </div>
              <div className="flex flex-wrap gap-3 text-[11px]">
                <span className="text-emerald-300">Only in active: {addedSkills.join(', ') || 'None'}</span>
                <span className="text-amber-300">Only in compared: {removedSkills.join(', ') || 'None'}</span>
              </div>
            </div>
          );
        })()}

        {/* Version Switcher Pills (horizontally scrollable on mobile, wraps cleanly on desktop) */}
        {cvVersions.length > 0 && (
          <div className="flex flex-nowrap overflow-x-auto pb-1.5 gap-2 sm:flex-wrap sm:overflow-visible">
            {cvVersions.map((ver) => (
              <div
                key={ver.id}
                className={`flex-shrink-0 inline-flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs border transition-all ${
                  activeVersion?.id === ver.id
                    ? 'bg-emerald-950 border-emerald-500 text-white font-semibold'
                    : 'bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-700'
                }`}
              >
                <button type="button" onClick={() => syncEditorFromVersion(ver)} className="text-left">
                  {ver.title} <span className="text-[10px] text-slate-400">(v{ver.version_number})</span>
                </button>
                <button
                  type="button"
                  onClick={() => handleDuplicateVersion(ver.id)}
                  aria-label={`Duplicate CV version ${ver.title}`}
                  className="text-slate-400 hover:text-cyan-300"
                  title="Duplicate saved CV version"
                >
                  <Copy className="w-3 h-3" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => handleDeleteVersion(ver.id)}
                  aria-label={`Delete CV version ${ver.title}`}
                  className="text-slate-400 hover:text-rose-400"
                  title="Delete saved CV version"
                >
                  <Trash2 className="w-3 h-3" aria-hidden="true" />
                </button>
              </div>
            ))}
          </div>
        )}

          {activeVersion && (
            <div className="space-y-4">
              {/* Mobile & Tablet Editor / Live Preview Segmented Switcher */}
              <div className="xl:hidden flex items-center gap-1.5 p-1 rounded-xl bg-slate-950 border border-slate-800">
                <button
                  type="button"
                  onClick={() => setStudioMobileTab('editor')}
                  aria-pressed={studioMobileTab === 'editor'}
                  className={`flex-1 py-2 rounded-lg text-xs font-bold transition-colors ${
                    studioMobileTab === 'editor'
                      ? 'bg-emerald-700 text-white'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  {t('cv.tabEditor')}
                </button>
                <button
                  type="button"
                  onClick={() => setStudioMobileTab('preview')}
                  aria-pressed={studioMobileTab === 'preview'}
                  className={`flex-1 py-2 rounded-lg text-xs font-bold transition-colors ${
                    studioMobileTab === 'preview'
                      ? 'bg-cyan-700 text-white'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  {t('cv.tabPreview')}
                </button>
              </div>

            <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
              {/* Left: Section Editor */}
              <div className={`space-y-3 bg-slate-950 border border-slate-800 rounded-xl p-4 ${studioMobileTab === 'preview' ? 'hidden xl:block' : 'block'}`}>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                    {t('cv.headlineLabel')}
                  </label>
                  <input
                    type="text"
                    value={editHeadline}
                    onChange={(e) => setEditHeadline(e.target.value)}
                    placeholder={isKa ? 'მაგ: უმცროსი ფინანსური ანალიტიკოსი / QA ინჟინერი' : 'e.g. Junior Financial Analyst / QA Engineer'}
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                    {t('cv.summaryLabel')}
                  </label>
                  <textarea
                    rows={4}
                    value={editSummary}
                    onChange={(e) => setEditSummary(e.target.value)}
                    placeholder={isKa ? 'მოკლე პროფესიული შეჯამება თქვენს ძლიერ მხარეებზე და მიზნობრივ პოზიციაზე...' : 'Concise professional summary grounded in your verified strengths...'}
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2.5 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                    {t('cv.skillsLabel')}
                  </label>
                  <input
                    type="text"
                    value={editSkillsText}
                    onChange={(e) => setEditSkillsText(e.target.value)}
                    placeholder={isKa ? 'Excel, SQL, ფინანსური ანალიზი, კომუნიკაცია, CRM' : 'Excel, SQL, Python, Financial Analysis, CRM'}
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                    {t('cv.workLabel')}
                  </label>
                  <textarea
                    rows={6}
                    value={editWorkBulletsText}
                    onChange={(e) => setEditWorkBulletsText(e.target.value)}
                    placeholder={
                      isKa
                        ? 'უმცროსი ანალიტიკოსი | თიბისი ბანკი | 2024 – დღემდე\n- მონაცემთა ყოველკვირეული ანგარიშგების მომზადება...'
                        : 'Junior Analyst | TBC Bank | 2024 – Present\n- Prepared weekly operational reports...'
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2.5 text-xs text-slate-200 font-mono focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                    {t('cv.educationLabel')}
                  </label>
                  <textarea
                    rows={3}
                    value={editEducationText}
                    onChange={(e) => setEditEducationText(e.target.value)}
                    placeholder={
                      isKa
                        ? 'ეკონომიკის მაგისტრი | თბილისის სახელმწიფო უნივერსიტეტი (თსუ) | ეკონომიკის ფაკულტეტი | 2024 – 2026 | 3.9/4.0 | სტატისტიკა, ეკონომეტრიკა'
                        : 'M.Sc. in Economics | Tbilisi State University (TSU) | Faculty of Economics | 2026 - Present | 3.9/4.0 | Statistics, Econometrics'
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs text-slate-200 font-mono focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                      {t('cv.projectsLabel')}
                    </label>
                    <textarea
                      rows={3}
                      value={editProjectsText}
                      onChange={(e) => setEditProjectsText(e.target.value)}
                      placeholder={
                        isKa
                          ? 'აკადემიური კვლევის პროექტი | თსუ | 2025\n- მაკროეკონომიკური მონაცემების ანალიზი...'
                          : 'Academic Research Project | TSU | 2025\n- Analyzed macroeconomic dataset...'
                      }
                      className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs text-slate-200 font-mono focus:outline-none focus:border-emerald-500"
                    />
                  </div>
                  <div className="space-y-2">
                    <div>
                      <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                        {t('cv.certsLabel')}
                      </label>
                      <textarea
                        rows={2}
                        value={editCertificationsText}
                        onChange={(e) => setEditCertificationsText(e.target.value)}
                        placeholder={isKa ? 'ACCA FA\nGoogle Data Analytics' : 'ACCA FA\nGoogle Data Analytics'}
                        className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                        {t('cv.languagesLabel')}
                      </label>
                      <input
                        type="text"
                        value={editLanguagesText}
                        onChange={(e) => setEditLanguagesText(e.target.value)}
                        placeholder={isKa ? 'ქართული: მშობლიური | ინგლისური: C1' : 'Georgian: Native | English: C1'}
                        className="w-full bg-slate-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
                      />
                    </div>
                  </div>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                      {t('cv.coverLetterLabel')}
                    </label>
                    <button type="button" disabled={drafting || !activeVersion}
                      className="rounded-lg px-3 py-2 bg-teal-400/10 text-teal-200 text-xs mb-2 hover:bg-teal-400/20"
                      onClick={async () => {
                        if (!activeVersion) return;
                        setDrafting(true); setDraft(null); setLetterError('');
                        try {
                          const result = await apiJson<NonNullable<typeof draft>>('/cv-versions/'+activeVersion.id+'/letter-draft', {
                            method: 'POST', body: { target_role: targetRole || activeVersion.target_role || editHeadline,
                              target_company: targetCompany || activeVersion.target_company, job_description: customJobDescription,
                              language: cvLanguage }
                          });
                          setDraft(result);
                        } catch (e) { setLetterError(e instanceof Error ? e.message : 'Request failed'); }
                        finally { setDrafting(false); }
                      }}>{drafting ? '…' : isKa ? 'წერილი შენახული CV-დან' : 'Draft from saved CV'}</button>
                    {letterError && <p role="alert" className="text-rose-300 text-xs">{letterError}</p>}
                    {draft && draft.version_id === activeVersion?.id && <div className="mb-3 p-3 bg-slate-950 rounded-xl text-xs space-y-3">
                      <div className="text-teal-300">{draft.engine === 'ai' ? (isKa ? 'AI შერჩევა' : 'AI evidence selection') : (isKa ? 'ადგილობრივი შერჩევა' : 'Local selection')} · {draft.matched.join(' · ')}</div>
                      <p className="whitespace-pre-wrap text-slate-200">{draft.draft}</p>
                      <button className="bg-teal-300 text-slate-950 px-3 py-2 rounded-lg" onClick={() => {
                        setEditCoverLetter(draft.draft); setDraft(null);
                      }}>{isKa ? 'ჩანაცვლება' : 'Replace editor text'}</button>
                      <button className="ml-3 text-slate-300" onClick={() => setDraft(null)}>{isKa ? 'გაუქმება' : 'Discard'}</button>
                    </div>}
                    <textarea
                      rows={4}
                      value={editCoverLetter}
                      onChange={(e) => setEditCoverLetter(e.target.value)}
                      placeholder={isKa ? 'ამ CV ვერსიაზე მიბმული სამოტივაციო / Cover წერილი...' : 'Persisted cover letter for this CV version...'}
                      className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold uppercase text-slate-400 mb-1">
                      {t('cv.motivationalLabel')}
                    </label>
                    <textarea
                      rows={4}
                      value={editMotivationalLetter}
                      onChange={(e) => setEditMotivationalLetter(e.target.value)}
                      placeholder={isKa ? 'სამოტივაციო წერილი ვაკანსიის პორტალებისთვის...' : 'Persisted motivational letter for this CV version...'}
                      className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
                    />
                  </div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <button
                      type="button"
                      onClick={handleSaveVersionEdits}
                      disabled={isSavingVersion || isOptimizingAi}
                      className="px-4 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-500 text-white text-xs font-semibold disabled:opacity-50"
                    >
                      {isSavingVersion ? (isKa ? 'ახლდება...' : 'Re-rendering...') : t('cv.saveAndRender')}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleAiOptimizeVersion()}
                      disabled={isOptimizingAi || isSavingVersion}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-gradient-to-r from-indigo-600 to-cyan-600 hover:from-indigo-500 hover:to-cyan-500 text-white text-xs font-semibold shadow-sm disabled:opacity-50"
                      title={
                        isKa
                          ? 'AI-ით გააუმჯობესეთ სტილი, შეჯამება და ATS საკვანძო სიტყვები ფაქტების გამოგონების გარეშე'
                          : 'Polish summary, bullets & ATS keyword alignment with AI (zero fabricated facts)'
                      }
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      <span>{isOptimizingAi ? t('cv.aiOptimizing') : t('cv.aiOptimizeBtn')}</span>
                    </button>
                  </div>
                  <div className="flex items-center gap-2 flex-wrap">
                    {editCoverLetter.trim() && (
                      <>
                        <button
                          type="button"
                          disabled={exportingLetterFmt !== null}
                          onClick={() =>
                            handleExportLetter(
                              editCoverLetter,
                              'docx',
                              activeVersion.target_role || undefined,
                              activeVersion.target_company || undefined
                            )
                          }
                          className="px-2.5 py-1.5 rounded-lg bg-amber-700 hover:bg-amber-600 text-white text-[11px] font-semibold disabled:opacity-50"
                        >
                          Export Letter .docx
                        </button>
                        <button
                          type="button"
                          disabled={exportingLetterFmt !== null}
                          onClick={() =>
                            handleExportLetter(
                              editCoverLetter,
                              'pdf',
                              activeVersion.target_role || undefined,
                              activeVersion.target_company || undefined
                            )
                          }
                          className="px-2.5 py-1.5 rounded-lg bg-amber-900 hover:bg-amber-800 text-amber-100 border border-amber-700 text-[11px] font-semibold disabled:opacity-50"
                        >
                          Export Letter .pdf
                        </button>
                      </>
                    )}
                    {activeVersion.docx_url && (
                      <button
                        type="button"
                        onClick={() =>
                          triggerCrossOriginDownload(activeVersion.docx_url!, activeVersion.docx_filename || 'Resume.docx')
                        }
                        className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-[11px] font-semibold"
                      >
                        Word (.docx)
                      </button>
                    )}
                    {activeVersion.pdf_url && (
                      <button
                        type="button"
                        onClick={() =>
                          triggerCrossOriginDownload(activeVersion.pdf_url!, activeVersion.pdf_filename || 'Resume.pdf')
                        }
                        className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] font-semibold border border-slate-700"
                      >
                        PDF
                      </button>
                    )}
                  </div>
                </div>
              </div>

              {/* Right: Live HTML Preview + Active Version ATS/Evidence Status */}
              <div className={`space-y-3 ${studioMobileTab === 'editor' ? 'hidden xl:block' : 'block'}`}>
                {activeVersion.structured_json?.ats_parse_report && (
                  <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-[11px]">
                    <span className="text-slate-300 font-semibold">
                      ATS PDF Check: <strong className="text-emerald-300">{activeVersion.structured_json.ats_parse_report.status}</strong> ({activeVersion.structured_json.ats_parse_report.score}/100)
                    </span>
                    <span className="text-slate-400">
                      {activeVersion.structured_json.ats_parse_report.page_count} page(s) · {activeVersion.structured_json.ats_parse_report.extracted_char_count} selectable chars
                    </span>
                  </div>
                )}
                <div className="bg-white rounded-xl overflow-hidden border border-slate-700 min-h-[420px]">
                  {activeVersion.rendered_html ? (
                    <iframe
                      title="CV Live Preview"
                      srcDoc={activeVersion.rendered_html}
                      className="w-full h-full min-h-[420px] border-0"
                      sandbox=""
                    />
                  ) : (
                    <div className="h-full flex items-center justify-center text-xs text-slate-400 p-6">
                      Click Save &amp; Re-Render to preview HTML layout.
                    </div>
                  )}
                </div>
              </div>
              {/* Live ATS Keyword Match Heatmap & CV A/B Callback Analytics */}
              <div className="xl:col-span-2 pt-2">
                <CVLiveMatchAndABPanel
                  versionId={activeVersion?.id}
                  jobTitle={targetRole || activeVersion?.target_role || ''}
                  jobDescription={customJobDescription}
                  liveText={`${editHeadline} ${editSummary} ${editSkillsText} ${editWorkBulletsText} ${editEducationText} ${editProjectsText}`}
                  onSelectVersion={(selectedId) => {
                    const matched = cvVersions.find((v) => v.id === selectedId);
                    if (matched) {
                      syncEditorFromVersion(matched);
                    }
                  }}
                />
              </div>
            </div>
            </div>
          )}
      </div>
    </div>
  );
};
