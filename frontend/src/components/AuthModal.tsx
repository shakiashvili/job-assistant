import React, { useState, useEffect } from 'react';
import { useEscapeKey } from '../hooks/useEscapeKey';
import { X, Lock, Mail, User, ShieldCheck, AlertCircle, ArrowRight, KeyRound, Sparkles, CheckCircle2, Settings2 } from 'lucide-react';
import { loginUser, registerUser, sendOtp, verifyOtp, fetchSmtpStatus, configureSmtp } from '../services/api';
import { UserProfile } from '../types';
import { useLanguage } from '../contexts/LanguageContext';

interface AuthModalProps {
  isOpen: boolean;
  onClose: () => void;
  onAuthSuccess: (user: UserProfile) => void;
  isGate?: boolean;
}

export const AuthModal: React.FC<AuthModalProps> = ({ isOpen, onClose, onAuthSuccess, isGate = false }) => {
  const { lang } = useLanguage();
  const isKa = lang === 'ka';
  const [mode, setMode] = useState<'otp' | 'login' | 'register'>('login');
  const [otpStep, setOtpStep] = useState<'request' | 'verify'>('request');
  const [email, setEmail] = useState('');
  const [otpCode, setOtpCode] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  // OTP delivery & local SMTP status
  const [smtpConfigured, setSmtpConfigured] = useState<boolean | null>(null);
  const [otpEnabled, setOtpEnabled] = useState<boolean>(true);
  const [otpAvailable, setOtpAvailable] = useState<boolean | null>(null);
  const [setupHint, setSetupHint] = useState<string>('');
  const [canConfigureLocalSmtp, setCanConfigureLocalSmtp] = useState<boolean>(true);
  const [showSmtpSetup, setShowSmtpSetup] = useState(false);
  const [smtpUser, setSmtpUser] = useState('');
  const [smtpAppPassword, setSmtpAppPassword] = useState('');
  const [smtpSaving, setSmtpSaving] = useState(false);

  useEffect(() => {
    if (!isOpen || mode !== 'otp') return;
    let active = true;
    fetchSmtpStatus()
      .then((res) => {
        if (active) {
          const avail = res.otp_available ?? res.smtp_configured;
          const localAllowed = res.can_configure_local_smtp ?? true;
          setSmtpConfigured(res.smtp_configured);
          setOtpEnabled(res.otp_enabled !== false);
          setOtpAvailable(avail);
          setSetupHint(res.setup_hint || '');
          setCanConfigureLocalSmtp(localAllowed);
          if (!avail && localAllowed) setShowSmtpSetup(true);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [isOpen, mode]);

  useEscapeKey(isOpen && !isGate, onClose);

  if (!isOpen) return null;

  const handleSaveSmtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setSmtpSaving(true);
    try {
      const targetUser = (smtpUser || email).trim();
      const res = await configureSmtp(targetUser, smtpAppPassword);
      setSmtpConfigured(res.smtp_configured);
      setShowSmtpSetup(false);
      setSmtpAppPassword('');
      if (!email) setEmail(targetUser);
      setInfoMsg(res.message);
    } catch (err: any) {
      setError(err.message || 'Could not authenticate Gmail App Password.');
    } finally {
      setSmtpSaving(false);
    }
  };

  const handleSendOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setLoading(true);

    try {
      const res = await sendOtp(email);
      setSmtpConfigured(res.smtp_configured);
      if (res.delivered === false) {
        setShowSmtpSetup(true);
        setError(
          res.message ||
            'Gmail SMTP is not configured locally. Save your Gmail App Password below or use Sign In / Register with Password.'
        );
        return;
      }
      setInfoMsg(res.message);
      setOtpStep('verify');
    } catch (err: any) {
      setError(err.message || 'Failed to send verification code. Please check your email.');
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      const res = await verifyOtp(email, otpCode);
      onAuthSuccess(res.user);
      onClose();
    } catch (err: any) {
      setError(err.message || 'Invalid or expired verification code.');
    } finally {
      setLoading(false);
    }
  };

  const handlePasswordSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (mode === 'register') {
      if (password !== confirmPassword) {
        setError(
          isKa
            ? 'პაროლები არ ემთხვევა. გთხოვთ გადაამოწმოთ ორივე ველი.'
            : 'Passwords do not match. Please verify both password fields.'
        );
        return;
      }
      if (new TextEncoder().encode(password).length > 72) {
        setError(
          isKa
            ? 'პაროლი არ უნდა აღემატებოდეს 72 UTF-8 ბაიტს.'
            : 'Password must not exceed 72 UTF-8 bytes.'
        );
        return;
      }
    }

    setLoading(true);

    try {
      if (mode === 'login') {
        const res = await loginUser(email, password);
        onAuthSuccess(res.user);
        onClose();
      } else {
        const res = await registerUser(email, password, fullName.trim() || 'Candidate');
        onAuthSuccess(res.user);
        onClose();
      }
    } catch (err: any) {
      setError(err.message || 'Authentication failed. Please verify credentials.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="auth-modal-title"
    >
      <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-md w-full p-6 shadow-2xl relative">
        {!isGate && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close sign-in dialog"
            className="absolute top-4 right-4 text-slate-300 hover:text-white p-1 rounded-lg hover:bg-slate-800 transition-colors"
          >
            <X className="w-5 h-5" aria-hidden="true" />
          </button>
        )}

        <div className="flex items-center gap-2 mb-6">
          <div className="w-9 h-9 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
            <ShieldCheck className="w-5 h-5" aria-hidden="true" />
          </div>
          <div>
            <h2 id="auth-modal-title" className="text-lg font-bold text-white">
              {mode === 'otp'
                ? isKa ? 'უსაფრთხო შესვლა კოდით (OTP)' : 'Passwordless Sign In'
                : mode === 'login'
                ? isKa ? 'შესვლა პაროლით' : 'Sign In with Password'
                : isKa ? 'ანგარიშის შექმნა' : 'Create Candidate Account'}
            </h2>
            <p className="text-xs text-slate-300">
              {mode === 'otp'
                ? isKa ? 'შედით ელფოსტაზე გამოგზავნილი 6-ნიშნა ერთჯერადი კოდით' : 'Sign in securely with a 6-digit one-time email code'
                : mode === 'login'
                ? isKa ? 'მართეთ თქვენი განაცხადები, CV ვერსიები და ვაკანსიები' : 'Access your applications, action plans & job matcher'
                : isKa ? 'შექმენით პროფილი CV სტუდიისა და ვაკანსიების ჭკვიანი ძიებისთვის' : 'Join TalentFlow to manage CVs, local & B2B remote applications'}
            </p>
          </div>
        </div>

        {/* 3-Way Mode Switcher */}
        <div className="grid grid-cols-3 gap-1 bg-slate-950 p-1 rounded-xl border border-slate-800 mb-5">
          {([
            { id: 'register' as const, label: isKa ? 'რეგისტრაცია' : 'Register', Icon: User },
            { id: 'login' as const, label: isKa ? 'შესვლა' : 'Sign In', Icon: Lock },
            { id: 'otp' as const, label: isKa ? 'ელფოსტის კოდი' : 'Email OTP', Icon: Sparkles },
          ]).map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => { setMode(id); if (id === 'otp') setOtpStep('request'); setError(null); setInfoMsg(null); }}
              className={`py-2 text-[11px] font-semibold rounded-lg transition-all flex items-center justify-center gap-1 ${
                mode === id ? 'bg-emerald-700 text-white shadow' : 'text-slate-400 hover:text-white'
              }`}
            >
              <Icon className="w-3 h-3" />
              <span>{label}</span>
            </button>
          ))}
        </div>

        {error && (
          <div className="mb-4 p-3 rounded-xl bg-rose-950/40 border border-rose-900/60 text-rose-300 text-xs space-y-2">
            <div className="flex items-start gap-2">
              <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
            {mode === 'register' && error.toLowerCase().includes('already exists') && (
              <div className="flex flex-wrap gap-2 pl-6">
                <button
                  type="button"
                  onClick={() => {
                    setMode('login');
                    setError(null);
                    setInfoMsg(
                      isKa
                        ? 'გადართულია შესვლის რეჟიმზე. შეიყვანეთ პაროლი ან აირჩიეთ ელფოსტის კოდი.'
                        : 'Switched to Sign In. Enter your password or switch to Email OTP.'
                    );
                  }}
                  className="px-2.5 py-1 rounded-lg bg-emerald-700 hover:bg-emerald-500 text-white font-semibold text-[11px] transition-colors"
                >
                  {isKa ? 'შესვლაზე გადასვლა' : 'Switch to Sign In'} &rarr;
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode('otp');
                    setOtpStep('request');
                    setError(null);
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold text-[11px] transition-colors"
                >
                  {isKa ? 'ელფოსტის კოდით შესვლა' : 'Use Email OTP'}
                </button>
              </div>
            )}
            {mode === 'login' && error.toLowerCase().includes('invalid email or password') && (
              <div className="pl-6">
                <button
                  type="button"
                  onClick={() => {
                    setMode('register');
                    setError(null);
                    setInfoMsg(null);
                  }}
                  className="px-2.5 py-1 rounded-lg bg-emerald-700/20 hover:bg-emerald-700/30 border border-emerald-500/40 text-emerald-300 font-semibold text-[11px] transition-colors"
                >
                  {isKa ? 'ახალი მომხმარებელი? შექმენით ანგარიში' : 'New user? Create Account'} &rarr;
                </button>
              </div>
            )}
          </div>
        )}

        {infoMsg && (
          <div className="mb-4 p-3 rounded-xl bg-emerald-950/40 border border-emerald-900/60 text-emerald-300 text-xs flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
            <span>{infoMsg}</span>
          </div>
        )}

        {/* 1. Passwordless OTP Flow */}
        {mode === 'otp' && otpStep === 'request' && (
          <div className="space-y-4">
            {otpAvailable === false && (!otpEnabled || !canConfigureLocalSmtp) ? (
              <div className="p-3.5 rounded-xl bg-amber-950/40 border border-amber-800/60 text-amber-200 text-xs space-y-2.5">
                <div className="flex items-start gap-2">
                  <AlertCircle className="w-4 h-4 text-amber-400 flex-shrink-0 mt-0.5" />
                  <span>
                    {isKa
                      ? 'ელფოსტის ერთჯერადი კოდი (OTP) ამ გარემოზე არ არის ჩართული (backend/.env-ში დაამატეთ RESEND_API_KEY ან GMAIL_USER + GMAIL_APP_PASSWORD). გთხოვთ შეხვიდეთ ელფოსტით და პაროლით.'
                      : `Passwordless Email OTP is not enabled on this deployment. ${
                          setupHint ||
                          'Please sign in or create an account using your email and password.'
                        }`}
                  </span>
                </div>
                <div className="flex gap-2 pl-6">
                  <button
                    type="button"
                    onClick={() => {
                      setMode('login');
                      setError(null);
                    }}
                    className="px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white font-semibold text-[11px]"
                  >
                    {isKa ? 'შესვლა პაროლით' : 'Use Password Sign In'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMode('register');
                      setError(null);
                    }}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold text-[11px]"
                  >
                    {isKa ? 'ანგარიშის შექმნა' : 'Create Account'}
                  </button>
                </div>
              </div>
            ) : (
            <form onSubmit={handleSendOtp} className="space-y-4">
              <div>
                <label htmlFor="auth-otp-email" className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1">
                  {isKa ? 'თქვენი ელფოსტა' : 'Your Email Address'}
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-3" aria-hidden="true" />
                  <input
                    id="auth-otp-email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@example.com"
                    className="w-full bg-slate-950 border border-slate-700 rounded-xl pl-9 pr-3 py-2.5 text-xs text-white placeholder-slate-400 focus:outline-none focus:border-emerald-400"
                  />
                </div>
                <p className="text-[11px] text-slate-300 mt-1.5">
                  {isKa
                    ? 'ელფოსტაზე გამოგიგზავნით 6-ნიშნა დამადასტურებელ კოდს. პაროლი არ არის საჭირო.'
                    : 'We will send a 6-digit verification code to your inbox. No password needed.'}
                </p>
              </div>

              <button
                type="submit"
                disabled={loading || !email}
                className="w-full py-2.5 rounded-xl bg-gradient-to-r from-emerald-700 to-teal-700 hover:from-emerald-400 hover:to-teal-500 text-white font-semibold text-xs flex items-center justify-center gap-2 shadow-lg shadow-emerald-600/25 transition-all disabled:opacity-50"
              >
                <span>
                  {loading
                    ? isKa ? 'კოდი იგზავნება...' : 'Sending Verification Code...'
                    : isKa ? 'ერთჯერადი კოდის გაგზავნა' : 'Send One-Time Code'}
                </span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>
            )}

            {smtpConfigured === false && canConfigureLocalSmtp && (
              <div className="pt-2 border-t border-slate-800">
                <button
                  type="button"
                  onClick={() => setShowSmtpSetup((v) => !v)}
                  className="text-[11px] text-emerald-400 hover:text-emerald-300 flex items-center gap-1.5 font-medium"
                >
                  <Settings2 className="w-3.5 h-3.5" />
                  <span>{showSmtpSetup ? 'Hide local Gmail SMTP setup' : 'Configure Gmail SMTP Sender (Local Only)'}</span>
                </button>

                {showSmtpSetup && (
                  <form onSubmit={handleSaveSmtp} className="mt-3 p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-2.5">
                    <p className="text-[11px] text-slate-400 leading-relaxed">
                      Stored strictly in local gitignored <code className="text-emerald-300">backend/.env</code> &mdash; never pushed to Git or logged. Requires a 16-char Google App Password.
                    </p>
                    <input
                      type="email"
                      required
                      value={smtpUser || email}
                      onChange={(e) => setSmtpUser(e.target.value)}
                      placeholder="Sender Gmail address"
                      className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:border-emerald-500"
                    />
                    <input
                      type="password"
                      required
                      value={smtpAppPassword}
                      onChange={(e) => setSmtpAppPassword(e.target.value)}
                      placeholder="16-char Google App Password"
                      className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:border-emerald-500"
                    />
                    <button
                      type="submit"
                      disabled={smtpSaving}
                      className="w-full py-2 rounded-lg bg-emerald-700 hover:bg-emerald-500 text-white font-semibold text-[11px] transition-colors disabled:opacity-50"
                    >
                      {smtpSaving ? 'Verifying with Gmail SMTP...' : 'Verify & Save Local SMTP'}
                    </button>
                  </form>
                )}
              </div>
            )}
          </div>
        )}

        {mode === 'otp' && otpStep === 'verify' && (
          <form onSubmit={handleVerifyOtp} className="space-y-4">
            <div>
              <div className="flex items-center justify-between mb-1">
                <label htmlFor="auth-otp-code" className="block text-xs font-semibold uppercase tracking-wider text-slate-300">
                  {isKa ? 'შეიყვანეთ 6-ნიშნა კოდი' : 'Enter 6-Digit Code'}
                </label>
                <button
                  type="button"
                  onClick={() => setOtpStep('request')}
                  className="text-[11px] text-emerald-300 hover:underline"
                >
                  {isKa ? 'ელფოსტის შეცვლა' : 'Change Email'}
                </button>
              </div>
              <div className="relative">
                <KeyRound className="w-4 h-4 text-slate-400 absolute left-3 top-3" aria-hidden="true" />
                <input
                  id="auth-otp-code"
                  type="text"
                  required
                  maxLength={6}
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, ''))}
                  placeholder="123456"
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl pl-9 pr-3 py-2.5 text-base tracking-widest text-center text-white focus:outline-none focus:border-emerald-400 font-mono font-bold"
                />
              </div>
              <p className="text-[11px] text-slate-400 mt-1.5 text-center">
                {isKa ? (
                  <>შეიყვანეთ <strong className="text-white">{email}</strong>-ზე გაგზავნილი კოდი (მოქმედებს 10 წთ)</>
                ) : (
                  <>Enter the code sent to <strong className="text-white">{email}</strong> (valid for 10 min)</>
                )}
              </p>
            </div>

            <button
              type="submit"
              disabled={loading || otpCode.length !== 6}
              className="w-full py-2.5 rounded-xl bg-gradient-to-r from-emerald-700 to-teal-700 hover:from-emerald-700 hover:to-teal-500 text-white font-semibold text-xs flex items-center justify-center gap-2 shadow-lg shadow-emerald-600/25 transition-all mt-4 disabled:opacity-50"
            >
              <span>
                {loading
                  ? isKa ? 'კოდი მოწმდება...' : 'Verifying Code...'
                  : isKa ? 'დადასტურება და შესვლა' : 'Verify & Sign In'}
              </span>
              <CheckCircle2 className="w-4 h-4" />
            </button>

            <div className="text-center pt-2">
              <button
                type="button"
                onClick={handleSendOtp}
                disabled={loading}
                className="text-[11px] text-slate-400 hover:text-emerald-300 underline"
              >
                {isKa ? 'კოდის ხელახლა გაგზავნა' : 'Resend code'}
              </button>
            </div>
          </form>
        )}

        {/* 2. Password Login & Register Flow */}
        {(mode === 'login' || mode === 'register') && (
          <form onSubmit={handlePasswordSubmit} className="space-y-4">
            {mode === 'register' && (
              <div>
                <label htmlFor="auth-full-name" className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1">
                  {isKa ? 'სახელი და გვარი' : 'Full Name'}
                </label>
                <div className="relative">
                  <User className="w-4 h-4 text-slate-400 absolute left-3 top-3" aria-hidden="true" />
                  <input
                    id="auth-full-name"
                    type="text"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder={isKa ? 'თქვენი სახელი და გვარი' : 'Your Full Name'}
                    className="w-full bg-slate-950 border border-slate-700 rounded-xl pl-9 pr-3 py-2.5 text-xs text-white placeholder-slate-400 focus:outline-none focus:border-emerald-400"
                  />
                </div>
              </div>
            )}

            <div>
              <label htmlFor="auth-email-input" className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1">
                {isKa ? 'ელფოსტა' : 'Email Address'}
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-3" aria-hidden="true" />
                <input
                  id="auth-email-input"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@company.com"
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl pl-9 pr-3 py-2.5 text-xs text-white placeholder-slate-400 focus:outline-none focus:border-emerald-400"
                />
              </div>
            </div>

            <div>
              <label htmlFor="auth-password-input" className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1">
                {isKa ? 'პაროლი' : 'Password'}{' '}
                {mode === 'register' && (
                  <span className="text-slate-300 font-normal">
                    {isKa ? '(მინ. 8 სიმბოლო)' : '(min 8 characters)'}
                  </span>
                )}
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" aria-hidden="true" />
                <input
                  id="auth-password-input"
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••••"
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl pl-9 pr-3 py-2.5 text-xs text-white placeholder-slate-400 focus:outline-none focus:border-emerald-400"
                />
              </div>
            </div>

            {mode === 'register' && (
              <div>
                <label htmlFor="auth-confirm-password" className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1">
                  {isKa ? 'გაიმეორეთ პაროლი' : 'Confirm Password'}
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" aria-hidden="true" />
                  <input
                    id="auth-confirm-password"
                    type="password"
                    required
                    minLength={8}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="••••••••••••"
                    className="w-full bg-slate-950 border border-slate-700 rounded-xl pl-9 pr-3 py-2.5 text-xs text-white placeholder-slate-400 focus:outline-none focus:border-emerald-400"
                  />
                </div>
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-xl bg-gradient-to-r from-emerald-700 to-teal-700 hover:from-emerald-400 hover:to-teal-500 text-white font-semibold text-xs flex items-center justify-center gap-2 shadow-lg shadow-emerald-600/25 transition-all mt-6 disabled:opacity-50"
            >
              <span>
                {loading
                  ? isKa ? 'მიმდინარეობს შესვლა...' : 'Authenticating...'
                  : mode === 'login'
                  ? isKa ? 'შესვლა' : 'Sign In'
                  : isKa ? 'ანგარიშის შექმნა' : 'Create Account'}
              </span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </button>
          </form>
        )}

        <div className="mt-4 text-center">
          <p className="text-[11px] text-slate-300">
            {isKa
              ? 'დაცულია bcrypt ჰეშირებით, HS256 ტოკენებით და brute-force შეზღუდვით.'
              : 'Protected with bcrypt hashing, HS256 tokens & rate-limited brute force protection.'}
          </p>
        </div>
      </div>
    </div>
  );
};
