import React, { useState, useEffect, useRef } from 'react';
import { useEscapeKey } from '../hooks/useEscapeKey';
import {
  X,
  Sparkles,
  ChevronDown,
  ChevronUp,
  Building2,
  CheckCircle,
  Save,
  AlertCircle,
  BookOpen,
  Mic,
  MicOff,
  Volume2,
  VolumeX,
  RotateCcw,
  Download,
  RefreshCw,
  Clock,
  HelpCircle,
  Layers,
  Trash2,
} from 'lucide-react';
import {
  prepareInterview,
  updateInterviewNotes,
  submitMockInterviewAnswer,
  deleteInterviewRound,
  downloadInterviewCheatSheetPdf,
} from '../services/api';
import { InterviewBrief, MockAnswerEvaluation } from '../types';
import { useLanguage } from '../contexts/LanguageContext';

interface InterviewPrepModalProps {
  isOpen: boolean;
  onClose: () => void;
  appId: string;
  companyName: string;
  jobTitle: string;
  initialRoundType?: string;
}

const ROUND_TABS = [
  { id: 'HR_SCREEN', labelEn: 'HR Screening', labelKa: 'HR გასაუბრება' },
  { id: 'ASSESSMENT_CASE', labelEn: 'Assessment / Case', labelKa: 'დავალება / ქეისი' },
  { id: 'TECH_INTERVIEW', labelEn: 'Technical / Role', labelKa: 'ტექნიკური / პროფილური' },
  { id: 'CULTURAL_FIT', labelEn: 'Cultural Fit', labelKa: 'გუნდთან შეხვედრა' },
  { id: 'FINAL_ROUND', labelEn: 'Final / Offer', labelKa: 'ფინალური რაუნდი' },
];

const toDisplayText = (val: unknown): string => {
  if (val == null) return '';
  if (typeof val === 'string') return val;
  if (typeof val === 'number' || typeof val === 'boolean') return String(val);
  if (typeof val === 'object') {
    const obj = val as Record<string, unknown>;
    for (const k of ['question', 'text', 'title', 'step', 'point', 'summary', 'tip', 'label', 'content', 'term']) {
      if (typeof obj[k] === 'string' && String(obj[k]).trim()) return String(obj[k]).trim();
    }
    const vals = Object.values(obj)
      .filter((v) => typeof v === 'string' && v.trim().length > 0)
      .map((v) => String(v).trim());
    return vals.slice(0, 2).join(' — ');
  }
  return String(val);
};

export const InterviewPrepModal: React.FC<InterviewPrepModalProps> = ({
  isOpen,
  onClose,
  appId,
  companyName,
  jobTitle,
  initialRoundType = 'HR_SCREEN',
}) => {
  const { lang, t } = useLanguage();
  const [prepLang, setPrepLang] = useState<'en' | 'ka'>(lang);
  const [roundType, setRoundType] = useState<string>(initialRoundType);
  const [modeTab, setModeTab] = useState<'brief' | 'mock'>('brief');
  const [brief, setBrief] = useState<InterviewBrief | null>(null);
  const [expandedQuestion, setExpandedQuestion] = useState<number | null>(null);
  const [mockIndex, setMockIndex] = useState<number>(0);
  const [mockAnswerText, setMockAnswerText] = useState<string>('');
  const [mockSubmitting, setMockSubmitting] = useState<boolean>(false);
  const [latestMockEval, setLatestMockEval] = useState<MockAnswerEvaluation | null>(null);
  const [notes, setNotes] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [downloadingPdf, setDownloadingPdf] = useState<boolean>(false);
  const [savingNotes, setSavingNotes] = useState<boolean>(false);
  const [notesSaved, setNotesSaved] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Web Speech API + AI Read-Aloud (TTS) + Live Interim Captions + Filler/Pacing Coach
  const [isRecording, setIsRecording] = useState(false);
  const [speechUnsupported, setSpeechUnsupported] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [interimTranscript, setInterimTranscript] = useState('');
  const [isSpeakingQuestion, setIsSpeakingQuestion] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const recognitionRef = useRef<any>(null);
  const timerRef = useRef<number | null>(null);
  const baseAnswerRef = useRef<string>('');
  const finalChunkRef = useRef<string>('');

  const stopSpeakingQuestion = () => {
    try {
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    } catch {
      // ignore
    }
    setIsSpeakingQuestion(false);
  };

  const toggleSpeakQuestion = (questionText: string) => {
    if (!questionText) return;
    if (isSpeakingQuestion) {
      stopSpeakingQuestion();
      return;
    }
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      setVoiceError(
        prepLang === 'ka'
          ? 'თქვენს ბრაუზერში ხმოვანი წაკითხვა (Text-to-Speech) მხარდაჭერილი არ არის.'
          : 'Browser Text-to-Speech is not supported in this environment.'
      );
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(questionText);
      utter.lang = prepLang === 'ka' ? 'ka-GE' : 'en-US';
      utter.rate = 0.98;
      utter.onend = () => setIsSpeakingQuestion(false);
      utter.onerror = () => setIsSpeakingQuestion(false);
      setIsSpeakingQuestion(true);
      setVoiceError(null);
      window.speechSynthesis.speak(utter);
    } catch {
      setIsSpeakingQuestion(false);
    }
  };

  useEffect(() => {
    setPrepLang(lang);
  }, [lang]);

  useEffect(() => {
    if (isOpen && initialRoundType) {
      setRoundType(initialRoundType);
    }
  }, [isOpen, initialRoundType]);

  useEffect(() => {
    if (isOpen && appId) {
      loadInterviewBrief(roundType, prepLang, false);
    }
    return () => {
      stopVoiceRecording();
      stopSpeakingQuestion();
    };
  }, [isOpen, appId, roundType, prepLang]);

  const stopVoiceRecording = () => {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // ignore
      }
      recognitionRef.current = null;
    }
    if (timerRef.current) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    setInterimTranscript('');
    setIsRecording(false);
  };

  const toggleVoiceRecording = () => {
    if (isRecording) {
      stopVoiceRecording();
      return;
    }
    stopSpeakingQuestion();
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) {
      setSpeechUnsupported(true);
      return;
    }
    setSpeechUnsupported(false);
    setVoiceError(null);
    baseAnswerRef.current = mockAnswerText.trim();
    finalChunkRef.current = '';
    const recognition = new SpeechRec();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = prepLang === 'ka' ? 'ka-GE' : 'en-US';
    recognition.onresult = (event: any) => {
      let finalBuf = '';
      let interimBuf = '';
      for (let i = 0; i < event.results.length; i += 1) {
        const piece = String(event.results[i][0]?.transcript || '');
        if (event.results[i].isFinal) {
          finalBuf += `${piece.trim()} `;
        } else {
          interimBuf += `${piece} `;
        }
      }
      finalChunkRef.current = finalBuf.trim();
      setInterimTranscript(interimBuf.trim());
      const combined = [baseAnswerRef.current, finalChunkRef.current, interimBuf.trim()]
        .filter(Boolean)
        .join(' ')
        .replace(/\s+/g, ' ')
        .trim();
      setMockAnswerText(combined);
    };
    recognition.onerror = (ev: any) => {
      const code = String(ev?.error || '');
      if (code === 'not-allowed' || code === 'service-not-allowed') {
        setVoiceError(
          prepLang === 'ka'
            ? 'მიკროფონზე წვდომა აკრძალულია — დაუშვით მიკროფონი ბრაუზერის მისამართის ველში.'
            : 'Microphone permission denied — allow mic access in your browser address bar and retry.'
        );
      } else if (code === 'no-speech') {
        setVoiceError(
          prepLang === 'ka'
            ? 'ხმა ვერ დაფიქსირდა — ისაუბრეთ მიკროფონთან უფრო ახლოს და სცადეთ თავიდან.'
            : 'No speech detected — speak closer to your microphone and try again.'
        );
      } else if (code === 'audio-capture') {
        setVoiceError(
          prepLang === 'ka'
            ? 'მიკროფონი ვერ მოიძებნა — შეამოწმეთ აუდიო მოწყობილობა.'
            : 'No microphone found — check your system audio input device.'
        );
      }
      stopVoiceRecording();
    };
    recognition.onend = () => {
      stopVoiceRecording();
    };
    recognitionRef.current = recognition;
    setIsRecording(true);
    try {
      recognition.start();
    } catch {
      setVoiceError(prepLang === 'ka' ? 'მიკროფონის ჩართვა ვერ მოხერხდა.' : 'Could not start microphone dictation.');
      stopVoiceRecording();
      return;
    }
    timerRef.current = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
  };

  const loadInterviewBrief = async (round: string, language: 'en' | 'ka', forceRefresh = false) => {
    setLoading(true);
    setError(null);
    setNotesSaved(false);
    try {
      const data = await prepareInterview(appId, round, language, forceRefresh);
      setBrief(data);
      setNotes(data.candidate_notes || '');
      setMockIndex(0);
      setMockAnswerText('');
      setLatestMockEval(null);
      if (data.predicted_questions && data.predicted_questions.length > 0) {
        setExpandedQuestion(data.predicted_questions[0].id);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to prepare interview intelligence.');
    } finally {
      setLoading(false);
    }
  };

  const handleSaveNotes = async () => {
    if (!brief) return;
    setSavingNotes(true);
    try {
      await updateInterviewNotes(appId, brief.round_id, notes, brief.status);
      setNotesSaved(true);
      setTimeout(() => setNotesSaved(false), 3000);
    } catch (err: any) {
      setError(err.message || 'Failed to save reflections');
    } finally {
      setSavingNotes(false);
    }
  };

  const handleSubmitMockAnswer = async () => {
    if (!brief || !mockAnswerText.trim()) return;
    const currentQ = brief.predicted_questions[mockIndex];
    if (!currentQ) return;
    stopVoiceRecording();
    setMockSubmitting(true);
    setError(null);
    try {
      const res = await submitMockInterviewAnswer(
        appId,
        brief.round_id,
        currentQ.id,
        mockAnswerText.trim(),
        prepLang
      );
      setLatestMockEval(res.evaluation);
      setBrief({ ...brief, mock_progress: res.mock_progress });
    } catch (err: any) {
      setError(err.message || 'Failed to evaluate mock answer');
    } finally {
      setMockSubmitting(false);
    }
  };

  const handleDownloadPdf = async () => {
    setDownloadingPdf(true);
    setError(null);
    try {
      await downloadInterviewCheatSheetPdf(appId, roundType, prepLang);
    } catch (err: any) {
      setError(err.message || 'Failed to download PDF cheat sheet');
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleDeleteSession = async () => {
    if (!brief) return;
    try {
      await deleteInterviewRound(appId, brief.round_id);
      setBrief(null);
      onClose();
    } catch (err: any) {
      setError(err.message || 'Failed to delete interview session');
    }
  };

  useEscapeKey(isOpen, onClose);

  if (!isOpen) return null;

  const wordCount = mockAnswerText.trim() ? mockAnswerText.trim().split(/\s+/).length : 0;
  const wpm = elapsedSec >= 5 && wordCount > 0 ? Math.round((wordCount / elapsedSec) * 60) : 0;
  const fillerMatches = mockAnswerText.match(/\b(?:um+|uh+|like|basically|actually|literally|you\s+know|sort\s+of|kind\s+of)\b|(?:\b(?:ანუ|ზოგადად|რეალურად)\b|ესე\s+იგი)/gi) || [];
  const fillerCount = fillerMatches.length;
  const answerLow = mockAnswerText.toLowerCase();
  const liveStarHints = {
    situation: /\b(?:when|at\s+[a-z]|during|in\s+my\s+role|project|team|company)\b|როცა|პროექტ|კომპანი|გუნდ/i.test(answerLow),
    task: /\b(?:goal|needed\s+to|responsible|challenge|problem|deadline|target)\b|მიზანი|ამოცანა|პრობლემა|პასუხისმგებ/i.test(answerLow),
    action: /\b(?:built|designed|implemented|created|fixed|automated|analyzed|led|collaborated|wrote|tested|migrated)\b|შევქმენი|ავაწყვე|გავაკეთე|დავნერგე|გავაანალიზე|ვმართე/i.test(answerLow),
    result: /\b(?:\d+%|reduced|improved|increased|saved|delivered|launched|resolved|outcome|result)\b|შედეგ|გაუმჯობეს|შემცირ|გაზარდ|დასრულ/i.test(answerLow),
  };
  const pacingColor =
    elapsedSec === 0
      ? 'text-slate-400'
      : elapsedSec < 45
      ? 'text-amber-300'
      : elapsedSec <= 95
      ? 'text-emerald-400'
      : 'text-rose-400';

  return (
    <div
      className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4 overflow-y-auto"
      role="dialog"
      aria-modal="true"
      aria-labelledby="interview-prep-dialog-title"
    >
      <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-4xl w-full max-h-[92vh] flex flex-col shadow-2xl overflow-hidden my-auto">
        {/* Header */}
        <div className="p-4 sm:p-5 border-b border-slate-800 flex flex-wrap items-center justify-between bg-slate-950/80 gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-emerald-700 to-teal-700 flex items-center justify-center text-white flex-shrink-0 shadow-md shadow-emerald-500/20">
              <Sparkles className="w-5 h-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <h2 id="interview-prep-dialog-title" className="text-base sm:text-lg font-bold text-white truncate">
                {t('interview.title')}: {companyName}
              </h2>
              <p className="text-xs text-slate-300 truncate">
                {prepLang === 'ka' ? 'პოზიცია:' : 'Role:'} <span className="text-slate-100">{jobTitle}</span>
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <div className="flex items-center bg-slate-900 border border-slate-700 rounded-lg p-0.5 text-[11px] font-bold">
              <button
                type="button"
                onClick={() => setPrepLang('en')}
                className={`px-2 py-1 rounded ${prepLang === 'en' ? 'bg-emerald-700 text-white' : 'text-slate-400 hover:text-white'}`}
              >
                EN
              </button>
              <button
                type="button"
                onClick={() => setPrepLang('ka')}
                className={`px-2 py-1 rounded ${prepLang === 'ka' ? 'bg-emerald-700 text-white' : 'text-slate-400 hover:text-white'}`}
              >
                ქარ
              </button>
            </div>
            <button
              type="button"
              onClick={handleDownloadPdf}
              disabled={downloadingPdf || loading}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-700 hover:bg-indigo-600 text-white text-xs font-semibold disabled:opacity-50"
            >
              <Download className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">{downloadingPdf ? '...' : t('interview.downloadCheatSheet')}</span>
            </button>
            <button
              type="button"
              onClick={() => loadInterviewBrief(roundType, prepLang, true)}
              disabled={loading}
              title="Regenerate with latest CV & notes"
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
            >
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close interview preparation dialog"
              className="p-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-slate-800 flex-shrink-0"
            >
              <X className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Round Selector Tabs + Brief / Mock Mode Switcher */}
        <div className="p-3 bg-slate-950 border-b border-slate-800/80 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 overflow-x-auto">
            {ROUND_TABS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setRoundType(tab.id)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-all ${
                  roundType === tab.id
                    ? 'bg-emerald-700 text-white shadow-sm'
                    : 'text-slate-400 hover:text-white hover:bg-slate-900'
                }`}
              >
                {prepLang === 'ka' ? tab.labelKa : tab.labelEn}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-1 bg-slate-900 p-1 rounded-lg border border-slate-800">
            <button
              type="button"
              onClick={() => setModeTab('brief')}
              className={`px-2.5 py-1 rounded text-[11px] font-semibold ${
                modeTab === 'brief' ? 'bg-slate-800 text-emerald-300' : 'text-slate-400 hover:text-white'
              }`}
            >
              {prepLang === 'ka' ? 'მომზადების გეგმა' : 'Prep Brief'}
            </button>
            <button
              type="button"
              onClick={() => setModeTab('mock')}
              className={`px-2.5 py-1 rounded text-[11px] font-semibold ${
                modeTab === 'mock' ? 'bg-slate-800 text-cyan-300' : 'text-slate-400 hover:text-white'
              }`}
            >
              {t('interview.mockCoach')} ({brief?.mock_progress?.answered_count ?? 0}/{brief?.predicted_questions?.length ?? 0})
            </button>
          </div>
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-5">
          {loading && (
            <div className="py-16 text-center space-y-3">
              <Sparkles className="w-8 h-8 text-emerald-400 animate-spin mx-auto" />
              <div className="text-sm font-semibold text-white">
                {prepLang === 'ka'
                  ? 'ვამზადებთ კომპანიის დოსიეს და ინტერვიუს კითხვებს...'
                  : 'Synthesizing Company Dossier, Stage Playbook & STAR Questions...'}
              </div>
              <p className="text-xs text-slate-400">
                {prepLang === 'ka'
                  ? 'ვეყრდნობით თქვენს რეალურ CV-ს, განათლებას და გამოცდილებას'
                  : 'Grounding all answers in your verified Profile Vault, Education & linked CV'}
              </p>
            </div>
          )}

          {error && (
            <div className="p-4 rounded-xl bg-rose-950/40 border border-rose-900/60 text-rose-300 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 flex-shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {!loading && brief && modeTab === 'mock' && (() => {
            const currentQ = brief.predicted_questions[mockIndex];
            const savedEval =
              latestMockEval && currentQ && latestMockEval.question_id === currentQ.id
                ? latestMockEval
                : (brief.mock_progress?.evaluations || []).find((ev) => currentQ && ev.question_id === currentQ.id) || null;
            return (
              <div className="space-y-4">
                <div className="flex items-center justify-between text-xs text-slate-300">
                  <span>
                    {prepLang === 'ka' ? 'კითხვა' : 'Question'} <strong>{mockIndex + 1}</strong> / <strong>{brief.predicted_questions.length}</strong>
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={mockIndex === 0}
                      onClick={() => {
                        stopVoiceRecording();
                        setMockIndex((i) => Math.max(0, i - 1));
                        setMockAnswerText('');
                        setElapsedSec(0);
                        setLatestMockEval(null);
                      }}
                      className="px-2.5 py-1 rounded-lg bg-slate-800 text-slate-200 disabled:opacity-40"
                    >
                      {prepLang === 'ka' ? 'წინა' : 'Previous'}
                    </button>
                    <button
                      type="button"
                      disabled={mockIndex >= brief.predicted_questions.length - 1}
                      onClick={() => {
                        stopVoiceRecording();
                        setMockIndex((i) => Math.min(brief.predicted_questions.length - 1, i + 1));
                        setMockAnswerText('');
                        setElapsedSec(0);
                        setLatestMockEval(null);
                      }}
                      className="px-2.5 py-1 rounded-lg bg-slate-800 text-slate-200 disabled:opacity-40"
                    >
                      {prepLang === 'ka' ? 'შემდეგი' : 'Next Question'}
                    </button>
                  </div>
                </div>
                {currentQ && (
                  <div className="p-4 rounded-xl bg-slate-950 border border-cyan-800/60 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">
                        {currentQ.category}
                      </span>
                      <button
                        type="button"
                        onClick={() => toggleSpeakQuestion(currentQ.question)}
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition-colors ${
                          isSpeakingQuestion
                            ? 'bg-cyan-700 text-white border-cyan-500'
                            : 'bg-slate-900 hover:bg-slate-800 text-cyan-300 border-cyan-800/70'
                        }`}
                      >
                        {isSpeakingQuestion ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
                        <span>
                          {isSpeakingQuestion
                            ? prepLang === 'ka' ? 'გაჩერება' : 'Stop Audio'
                            : prepLang === 'ka' ? 'კითხვის მოსმენა' : 'Listen to Question'}
                        </span>
                      </button>
                    </div>
                    <div className="text-sm font-semibold text-white">{currentQ.question}</div>
                  </div>
                )}

                {/* Interactive Voice Coach + Live Captions + Delivery Metrics */}
                <div className="p-3 rounded-xl bg-slate-950/90 border border-slate-800 space-y-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={toggleVoiceRecording}
                        className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition-colors ${
                          isRecording
                            ? 'bg-rose-600 hover:bg-rose-500 text-white animate-pulse'
                            : 'bg-emerald-700 hover:bg-emerald-600 text-white'
                        }`}
                      >
                        {isRecording ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
                        <span>
                          {isRecording
                            ? t('interview.voiceStop')
                            : mockAnswerText.trim()
                            ? prepLang === 'ka' ? 'ხმის დამატება (გაგრძელება)' : 'Resume Voice (Append)'
                            : t('interview.voiceStart')}
                        </span>
                      </button>
                      {(mockAnswerText.trim() || elapsedSec > 0) && (
                        <button
                          type="button"
                          onClick={() => {
                            stopVoiceRecording();
                            setMockAnswerText('');
                            setElapsedSec(0);
                            setVoiceError(null);
                            baseAnswerRef.current = '';
                            finalChunkRef.current = '';
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-300 border border-slate-700 text-[11px] font-semibold"
                        >
                          <RotateCcw className="w-3 h-3" />
                          <span>{prepLang === 'ka' ? 'გასუფთავება' : 'Reset'}</span>
                        </button>
                      )}
                      {speechUnsupported && (
                        <span className="text-[11px] text-amber-300">
                          {prepLang === 'ka'
                            ? 'ხმოვანი ჩაწერისთვის გამოიყენეთ Chrome ან Edge — პასუხის აკრეფა ქვემოთაც შეგიძლიათ.'
                            : 'Voice dictation requires Chrome/Edge — type your answer below.'}
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2.5 font-mono text-[11px]">
                      <span className={`flex items-center gap-1 font-bold ${pacingColor}`}>
                        <Clock className="w-3.5 h-3.5" />
                        {elapsedSec}s <span className="text-slate-500">(60–90s)</span>
                      </span>
                      <span className="text-slate-300">{wordCount} {prepLang === 'ka' ? 'სიტყვა' : 'words'}</span>
                      {wpm > 0 && (
                        <span className={wpm > 165 ? 'text-rose-300' : wpm >= 115 ? 'text-emerald-300' : 'text-amber-300'}>
                          {wpm} WPM {wpm > 165 ? '(fast)' : wpm >= 115 ? '(ideal)' : '(slow)'}
                        </span>
                      )}
                      <span className={fillerCount >= 4 ? 'text-amber-300 font-semibold' : 'text-slate-400'}>
                        {prepLang === 'ka' ? 'პარაზიტი სიტყვები' : 'Fillers'}: {fillerCount}
                      </span>
                    </div>
                  </div>

                  {isRecording && interimTranscript && (
                    <div className="px-2.5 py-1.5 rounded-lg bg-emerald-950/40 border border-emerald-800/50 text-[11px] text-emerald-200 italic">
                      🎙 {interimTranscript}...
                    </div>
                  )}

                  {voiceError && (
                    <div className="px-2.5 py-1.5 rounded-lg bg-amber-950/40 border border-amber-800/60 text-[11px] text-amber-200">
                      {voiceError}
                    </div>
                  )}

                  {/* Live STAR Checklist as Candidate Speaks */}
                  <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[10px]">
                    <span className="text-slate-400 font-semibold uppercase tracking-wider mr-1">
                      {prepLang === 'ka' ? 'STAR ცოცხალი ჩეკლისტი:' : 'Live STAR Signals:'}
                    </span>
                    {([
                      ['situation', 'Situation'],
                      ['task', 'Task'],
                      ['action', 'Action'],
                      ['result', 'Result'],
                    ] as const).map(([key, label]) => (
                      <span
                        key={key}
                        className={`px-2 py-0.5 rounded font-semibold border ${
                          liveStarHints[key]
                            ? 'bg-emerald-950/70 text-emerald-300 border-emerald-700/70'
                            : 'bg-slate-900 text-slate-400 border-slate-800'
                        }`}
                      >
                        {liveStarHints[key] ? '✓ ' : '○ '}
                        {label}
                      </span>
                    ))}
                  </div>
                </div>

                <textarea
                  rows={5}
                  value={mockAnswerText}
                  onChange={(e) => setMockAnswerText(e.target.value)}
                  placeholder={
                    prepLang === 'ka'
                      ? 'დაწერეთ ან ჩაწერეთ ხმით თქვენი პასუხი STAR მეთოდით (სიტუაცია, ამოცანა, მოქმედება, შედეგი)...'
                      : 'Speak or write your answer using real examples (Situation, Task, Action, Result)...'
                  }
                  className="w-full bg-slate-950 border border-slate-800 rounded-xl p-3 text-xs text-white focus:outline-none focus:border-cyan-500"
                />
                <div className="flex justify-end">
                  <button
                    type="button"
                    disabled={mockSubmitting || mockAnswerText.trim().length < 5}
                    onClick={handleSubmitMockAnswer}
                    className="px-4 py-2 rounded-xl bg-cyan-700 hover:bg-cyan-600 text-white text-xs font-semibold disabled:opacity-50"
                  >
                    {mockSubmitting
                      ? prepLang === 'ka' ? 'ფასდება...' : 'Evaluating...'
                      : prepLang === 'ka' ? 'შეაფასე ჩემი პასუხი (AI Coach)' : 'Evaluate My Answer (AI Coach)'}
                  </button>
                </div>

                {savedEval && (
                  <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-white">
                        {prepLang === 'ka' ? 'AI ინტერვიუ მწვრთნელის შეფასება' : 'AI Interview Coach Feedback'}
                      </span>
                      <div className="flex items-center gap-2 font-mono font-bold text-emerald-300 text-sm">
                        <span>
                          {((savedEval as any).score_out_of_10 ?? Math.max(1, Math.round((savedEval.relevance_score || 0) / 10 * 10) / 10))}/10
                        </span>
                        <span className="text-xs text-slate-400">({savedEval.relevance_score}/100)</span>
                      </div>
                    </div>

                    {savedEval.rubric_scores && (() => {
                      const rs = savedEval.rubric_scores as Record<string, number | undefined>;
                      const items: Array<[string, number]> = [
                        [prepLang === 'ka' ? 'სიზუსტე' : 'Accuracy', rs.technical_accuracy ?? rs.accuracy ?? 0],
                        ['STAR', rs.star_completeness ?? rs.star_structure ?? 0],
                        [prepLang === 'ka' ? 'სიცხადე' : 'Clarity', rs.clarity ?? 0],
                        [prepLang === 'ka' ? 'ლაკონურობა' : 'Conciseness', rs.conciseness ?? 0],
                      ];
                      return (
                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                          {items.map(([lbl, val]) => (
                            <div key={String(lbl)} className="p-2 rounded-lg bg-slate-900 border border-slate-800 text-center">
                              <div className="text-[10px] uppercase text-slate-400">{lbl}</div>
                              <div className="text-sm font-bold text-cyan-300">{val}/100</div>
                            </div>
                          ))}
                        </div>
                      );
                    })()}

                    <div className="flex flex-wrap gap-2 text-[11px]">
                      {(['situation', 'task', 'action', 'result'] as const).map((k) => (
                        <span
                          key={k}
                          className={`px-2 py-0.5 rounded uppercase font-semibold ${
                            savedEval.star_coverage[k]
                              ? 'bg-emerald-950 text-emerald-300 border border-emerald-800'
                              : 'bg-amber-950 text-amber-300 border border-amber-800'
                          }`}
                        >
                          {k}: {savedEval.star_coverage[k] ? 'covered' : 'missing'}
                        </span>
                      ))}
                    </div>

                    {savedEval.followup_probe && (
                      <div className="p-3 rounded-lg bg-indigo-950/40 border border-indigo-800/60 text-indigo-200">
                        <div className="font-bold text-[11px] uppercase text-indigo-300 mb-0.5">
                          Interviewer Follow-Up Probe
                        </div>
                        <p>{savedEval.followup_probe}</p>
                      </div>
                    )}

                    {savedEval.stronger_rewrite && (
                      <div className="p-3 rounded-lg bg-emerald-950/30 border border-emerald-800/60 text-emerald-100">
                        <div className="font-bold text-[11px] uppercase text-emerald-300 mb-0.5">
                          Grounded Stronger Rewrite (Zero Fabricated Facts)
                        </div>
                        <p className="leading-relaxed">{savedEval.stronger_rewrite}</p>
                      </div>
                    )}

                    {savedEval.missing_points.length > 0 && (
                      <div className="text-amber-300 space-y-0.5">
                        <div className="font-semibold">Missing points:</div>
                        <ul className="list-disc pl-4">
                          {savedEval.missing_points.map((mp, idx) => (
                            <li key={idx}>{mp}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    <div className="text-slate-300 space-y-0.5">
                      <div className="font-semibold text-cyan-300">Coaching suggestions:</div>
                      <ul className="list-disc pl-4">
                        {savedEval.improvement_suggestions.map((sg, idx) => (
                          <li key={idx}>{sg}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}
              </div>
            );
          })()}

          {!loading && brief && modeTab === 'brief' && (
            <>
              {/* Previous Round Continuity Banner */}
              {brief.previous_round_context && brief.previous_round_context.length > 0 && (
                <div className="p-3.5 rounded-xl bg-indigo-950/40 border border-indigo-800/60 text-xs space-y-1">
                  <div className="font-bold text-indigo-300 uppercase tracking-wider text-[11px]">
                    {t('interview.continuity')}
                  </div>
                  <ul className="list-disc pl-4 text-slate-300 space-y-0.5">
                    {brief.previous_round_context.map((item, idx) => (
                      <li key={idx}>{toDisplayText(item)}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Stage Playbook */}
              {brief.stage_playbook && (Array.isArray(brief.stage_playbook) ? brief.stage_playbook.length > 0 : true) && (
                <div className="p-4 rounded-xl bg-slate-950 border border-emerald-800/50 space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 font-bold text-emerald-400 uppercase tracking-wider text-[11px]">
                      <Layers className="w-4 h-4" />
                      <span>
                        {t('interview.playbook')}
                        {!Array.isArray(brief.stage_playbook) && brief.stage_playbook.label ? `: ${brief.stage_playbook.label}` : ''}
                      </span>
                    </div>
                    {!Array.isArray(brief.stage_playbook) && brief.stage_playbook.duration && (
                      <span className="text-[11px] font-mono text-slate-400">{brief.stage_playbook.duration}</span>
                    )}
                  </div>
                  {!Array.isArray(brief.stage_playbook) && brief.stage_playbook.focus && (
                    <p className="text-slate-200">{brief.stage_playbook.focus}</p>
                  )}
                  {(() => {
                    const list = Array.isArray(brief.stage_playbook)
                      ? brief.stage_playbook
                      : brief.stage_playbook.checklist || [];
                    return list.length > 0 ? (
                      <ul className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 pt-1 text-slate-300">
                        {list.map((c: unknown, idx: number) => (
                          <li key={idx} className="flex items-start gap-1.5">
                            <CheckCircle className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0 mt-0.5" />
                            <span>{toDisplayText(c)}</span>
                          </li>
                        ))}
                      </ul>
                    ) : null;
                  })()}
                </div>
              )}

              {/* Company & Role Dossier */}
              <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2.5 text-xs">
                <div className="flex items-center gap-2 font-bold text-emerald-400 uppercase tracking-wider text-[11px]">
                  <Building2 className="w-4 h-4" />
                  <span>{t('interview.dossier')}</span>
                </div>
                <p className="text-slate-300 leading-relaxed">{brief.company_intel}</p>
                {brief.company_dossier && (() => {
                  const d = brief.company_dossier as Record<string, any>;
                  const missionText = d.mission_and_model || d.business_model || d.company_history;
                  const historyText = d.company_history && d.business_model ? d.company_history : null;
                  const roleScopeText = d.role_scope;
                  const roleExpList: unknown[] = Array.isArray(d.role_expectations) ? d.role_expectations : [];
                  const hiringSignals: unknown[] = Array.isArray(d.hiring_signals) ? d.hiring_signals : [];
                  const redFlags: unknown[] = Array.isArray(d.red_flags_to_probe)
                    ? d.red_flags_to_probe
                    : Array.isArray(d.red_flags_to_watch)
                    ? d.red_flags_to_watch
                    : [];
                  return (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
                      {missionText && (
                        <div className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800 space-y-1">
                          <div className="text-[10px] font-bold uppercase text-cyan-400">
                            {prepLang === 'ka' ? 'ბიზნეს-მოდელი და პროფილი' : 'Business Model & Mission'}
                          </div>
                          {historyText && <div className="text-slate-300">{toDisplayText(historyText)}</div>}
                          <div className="text-slate-300">{toDisplayText(missionText)}</div>
                        </div>
                      )}
                      {(roleScopeText || roleExpList.length > 0) && (
                        <div className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800">
                          <div className="text-[10px] font-bold uppercase text-cyan-400 mb-1">
                            {prepLang === 'ka' ? 'როლის მოლოდინები და პასუხისმგებლობები' : 'Role Scope & Expectations'}
                          </div>
                          {roleScopeText ? (
                            <div className="text-slate-300">{toDisplayText(roleScopeText)}</div>
                          ) : (
                            <ul className="list-disc pl-4 text-slate-300 space-y-0.5">
                              {roleExpList.map((item, i) => (
                                <li key={i}>{toDisplayText(item)}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                      {hiringSignals.length > 0 && (
                        <div className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800">
                          <div className="text-[10px] font-bold uppercase text-emerald-400 mb-1">
                            {prepLang === 'ka' ? 'მთავარი შერჩევის სიგნალები' : 'Key Hiring Signals'}
                          </div>
                          <ul className="list-disc pl-4 text-slate-300 space-y-0.5">
                            {hiringSignals.map((sig, i) => (
                              <li key={i}>{toDisplayText(sig)}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {redFlags.length > 0 && (
                        <div className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800">
                          <div className="text-[10px] font-bold uppercase text-amber-400 mb-1">
                            {prepLang === 'ka' ? 'დასაზუსტებელი საკითხები / რისკები' : 'Areas to Clarify / Watch Out For'}
                          </div>
                          <ul className="list-disc pl-4 text-slate-300 space-y-0.5">
                            {redFlags.map((rf, i) => (
                              <li key={i}>{toDisplayText(rf)}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  );
                })()}
              </div>

              {/* Vacancy-Specific Prep Plan */}
              {brief.prep_plan && brief.prep_plan.length > 0 && (
                <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2 text-xs">
                  <div className="font-bold text-cyan-300 uppercase tracking-wider text-[11px]">
                    {prepLang === 'ka' ? 'ვაკანსიაზე მორგებული მომზადების გეგმა' : 'Vacancy-Specific Preparation Plan'}
                  </div>
                  <ul className="space-y-1 text-slate-300">
                    {brief.prep_plan.map((step, sIdx) => (
                      <li key={sIdx}>{toDisplayText(step)}</li>
                    ))}
                  </ul>
                  {brief.experience_gaps && brief.experience_gaps.length > 0 && (
                    <div className="pt-1 text-[11px] text-amber-300">
                      {prepLang === 'ka' ? 'გულწრფელად მოსამზადებელი თემები: ' : 'Potential JD Gap Topics to Prepare Honestly: '}
                      <strong>{brief.experience_gaps.map((g) => toDisplayText(g)).join(', ')}</strong>
                    </div>
                  )}
                </div>
              )}

              {/* Predicted Questions Accordion */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                    <BookOpen className="w-4 h-4 text-indigo-400" />
                    <span>{t('interview.questions')}</span>
                  </h3>
                  <span className="text-[11px] text-slate-400">
                    {brief.predicted_questions.length} prepared
                  </span>
                </div>

                <div className="space-y-2">
                  {brief.predicted_questions.map((q) => {
                    const isExpanded = expandedQuestion === q.id;
                    return (
                      <div
                        key={q.id}
                        className="rounded-xl border border-slate-800 bg-slate-950/60 overflow-hidden transition-all"
                      >
                        <button
                          type="button"
                          onClick={() => setExpandedQuestion(isExpanded ? null : q.id)}
                          className="w-full text-left p-3.5 flex items-start justify-between gap-3 hover:bg-slate-800/40"
                        >
                          <div className="flex items-start gap-2.5 min-w-0">
                            <span className="text-[11px] font-bold text-emerald-400 font-mono pt-0.5">#{q.id}</span>
                            <div className="min-w-0">
                              <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded mr-2 bg-blue-950 text-blue-300 border border-blue-800">
                                {q.category}
                              </span>
                              <span className="text-xs font-semibold text-white leading-snug">{toDisplayText(q.question)}</span>
                            </div>
                          </div>
                          {isExpanded ? (
                            <ChevronUp className="w-4 h-4 text-slate-400 flex-shrink-0 mt-0.5" />
                          ) : (
                            <ChevronDown className="w-4 h-4 text-slate-400 flex-shrink-0 mt-0.5" />
                          )}
                        </button>
                        {isExpanded && q.star_strategy && (
                          <div className="p-3.5 pt-0 border-t border-slate-800/60 space-y-2 bg-slate-900/40 text-xs">
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px] pt-2">
                              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                                <span className="font-bold text-amber-400 uppercase text-[10px] block mb-0.5">Situation</span>
                                <span className="text-slate-300">{q.star_strategy.situation}</span>
                              </div>
                              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                                <span className="font-bold text-emerald-400 uppercase text-[10px] block mb-0.5">Task</span>
                                <span className="text-slate-300">{q.star_strategy.task}</span>
                              </div>
                              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                                <span className="font-bold text-indigo-400 uppercase text-[10px] block mb-0.5">Action</span>
                                <span className="text-slate-300">{q.star_strategy.action}</span>
                              </div>
                              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                                <span className="font-bold text-emerald-400 uppercase text-[10px] block mb-0.5">Result</span>
                                <span className="text-slate-300">{q.star_strategy.result}</span>
                              </div>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Technical / Domain Glossary (previously hidden!) */}
              {brief.technical_glossary && brief.technical_glossary.length > 0 && (
                <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2.5 text-xs">
                  <div className="font-bold text-purple-300 uppercase tracking-wider text-[11px] flex items-center gap-1.5">
                    <BookOpen className="w-4 h-4" />
                    <span>{t('interview.glossary')}</span>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {brief.technical_glossary.map((g, idx) => (
                      <div key={idx} className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800">
                        <div className="font-bold text-white">{toDisplayText(typeof g === 'object' && g !== null ? g.term : g)}</div>
                        <div className="text-slate-300 text-[11px] mt-0.5">
                          {typeof g === 'object' && g !== null ? toDisplayText(g.definition) : ''}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Smart Questions to Ask the Interviewer (previously hidden!) */}
              {brief.follow_up_questions && brief.follow_up_questions.length > 0 && (
                <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2 text-xs">
                  <div className="font-bold text-amber-300 uppercase tracking-wider text-[11px] flex items-center gap-1.5">
                    <HelpCircle className="w-4 h-4" />
                    <span>{t('interview.followUps')}</span>
                  </div>
                  <ul className="space-y-1.5 text-slate-200 list-disc pl-4">
                    {brief.follow_up_questions.map((fq, idx) => (
                      <li key={idx}>{toDisplayText(fq)}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Personal Reflections & Continuity Notes */}
              <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-200">
                    {prepLang === 'ka' ? 'პირადი შენიშვნები (გამოიყენება შემდეგი რაუნდისთვის)' : 'Round Notes & Reflections (feeds next round continuity)'}
                  </span>
                  {notesSaved && (
                    <span className="text-[11px] text-emerald-400 font-semibold flex items-center gap-1">
                      <CheckCircle className="w-3.5 h-3.5" /> Saved
                    </span>
                  )}
                </div>
                <textarea
                  rows={3}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Record interviewer names, questions asked, salary range mentioned, or next steps..."
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl p-3 text-xs text-white focus:outline-none focus:border-emerald-500"
                />
                <div className="flex items-center justify-between">
                  <button
                    type="button"
                    onClick={handleDeleteSession}
                    className="flex items-center gap-1 text-[11px] text-rose-400 hover:text-rose-300"
                  >
                    <Trash2 className="w-3.5 h-3.5" /> Delete Round
                  </button>
                  <button
                    type="button"
                    onClick={handleSaveNotes}
                    disabled={savingNotes}
                    className="flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white text-xs font-semibold disabled:opacity-50"
                  >
                    <Save className="w-3.5 h-3.5" />
                    <span>{savingNotes ? 'Saving...' : 'Save Notes'}</span>
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
