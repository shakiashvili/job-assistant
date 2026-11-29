import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';

export type AppLanguage = 'en' | 'ka';

const STORAGE_KEY = 'talentflow_ui_language';

const TRANSLATIONS: Record<AppLanguage, Record<string, string>> = {
  en: {
    'nav.home': 'Home',
    'nav.jobs': 'Jobs',
    'nav.tracker': 'Tracker',
    'nav.cvStudio': 'CV Studio',
    'nav.profile': 'Profile',
    'nav.b2b': 'Remote & B2B',
    'nav.plans': 'Action Plans',
    'nav.admin': 'Admin Panel',
    'nav.more': 'More',
    'nav.tagline': 'Career Discovery, Tailored CVs & Hiring Lifecycle OS',
    'nav.shareRepo': 'Share Repository',
    'nav.signIn': 'Sign In',
    'nav.signOut': 'Sign Out',
    'lang.switchLabel': 'Switch UI Language',
    'stage.Discovered': 'Discovered',
    'stage.Applied': 'Applied',
    'stage.HR Screening': 'HR Screening',
    'stage.Assessment / Case': 'Assessment / Case',
    'stage.Technical / Role Interview': 'Technical / Role Interview',
    'stage.Cultural Fit / Final Round': 'Cultural Fit / Final Round',
    'stage.Offer': 'Offer',
    'stage.Rejected': 'Rejected',
    'tracker.title': 'Application Pipeline & Hiring Lifecycle',
    'tracker.boardTab': 'Kanban Board',
    'tracker.contactsTab': 'Contacts & Referrals',
    'tracker.gmailSync': 'Scan Gmail Replies',
    'tracker.compareOffers': 'Compare Offers',
    'tracker.staleBannerTitle': 'Stale Applications Need Follow-Up (5+ Days)',
    'tracker.followUpBtn': 'Draft Follow-Up',
    'tracker.prepInterviewBtn': 'AI Interview Copilot',
    'tracker.assessmentBtn': 'Assessment Copilot',
    'tracker.scheduleCalendarBtn': 'Schedule + T-24h Prep',
    'tracker.rejectionBtn': 'Rejection Post-Mortem',
    'tracker.offerBtn': 'Offer & Negotiation',
    'interview.title': 'AI Interview Copilot',
    'interview.dossier': 'Company & Role Dossier',
    'interview.playbook': 'Stage Playbook',
    'interview.questions': 'Predicted Questions & STAR Strategy',
    'interview.glossary': 'Key Terminology & Glossary',
    'interview.followUps': 'Smart Questions to Ask the Interviewer',
    'interview.mockCoach': 'AI Mock Interview Coach',
    'interview.voiceStart': 'Start Voice Answer',
    'interview.voiceStop': 'Stop Recording',
    'interview.downloadCheatSheet': '1-Page Prep Cheat Sheet (PDF)',
    'interview.continuity': 'Previous Round Continuity',
    'cv.liveMatch': 'Live ATS Match & Keyword Heatmap',
    'cv.abAnalytics': 'CV Version Callback Analytics',
    'cv.tailoredBtn': 'Build Tailored CV + Cover Letter',
    'profile.linkedinTitle': 'LinkedIn Profile Optimizer (EN / KA)',
    'profile.linkedinBtn': 'Optimize My LinkedIn Profile',
    'profile.telegramTitle': 'Telegram Instant Vacancy & Interview Alerts',
    'dashboard.weeklyTitle': 'Weekly Job-Search Momentum',
    'dashboard.funnelTitle': 'Hiring Conversion Funnel & Bottlenecks',
    'plans.title': 'Skill Action Plans & Gap Closers',
    'discovery.trustVerified': 'High Trust',
    'discovery.trustCaution': 'Caution',
    'discovery.trustGhost': 'Ghost Risk',
  },
  ka: {
    'nav.home': 'მთავარი',
    'nav.jobs': 'ვაკანსიები',
    'nav.tracker': 'ტრეკერი',
    'nav.cvStudio': 'CV სტუდია',
    'nav.profile': 'პროფილი',
    'nav.b2b': 'დისტანციური / B2B',
    'nav.plans': 'სამოქმედო გეგმები',
    'nav.admin': 'ადმინ პანელი',
    'nav.more': 'მეტი',
    'nav.tagline': 'ვაკანსიების აღმოჩენა, მორგებული CV და დასაქმების სრული ციკლი',
    'nav.shareRepo': 'რეპოზიტორიის გაზიარება',
    'nav.signIn': 'შესვლა',
    'nav.signOut': 'გასვლა',
    'lang.switchLabel': 'ინტერფეისის ენის შეცვლა',
    'stage.Discovered': 'აღმოჩენილი',
    'stage.Applied': 'გაგზავნილი',
    'stage.HR Screening': 'HR გასაუბრება',
    'stage.Assessment / Case': 'დავალება / ქეისი',
    'stage.Technical / Role Interview': 'ტექნიკური / პროფილური ინტერვიუ',
    'stage.Cultural Fit / Final Round': 'ფინალური რაუნდი / გუნდთან შეხვედრა',
    'stage.Offer': 'შეთავაზება (Offer)',
    'stage.Rejected': 'უარყოფილი',
    'tracker.title': 'განაცხადების კანბანი და დასაქმების ციკლი',
    'tracker.boardTab': 'კანბან დაფა',
    'tracker.contactsTab': 'კონტაქტები და რეკომენდაციები',
    'tracker.gmailSync': 'Gmail პასუხების სკანირება',
    'tracker.compareOffers': 'შეთავაზებების შედარება',
    'tracker.staleBannerTitle': 'განაცხადები შეხსენებას საჭიროებს (5+ დღე)',
    'tracker.followUpBtn': 'შეხსენების წერილი',
    'tracker.prepInterviewBtn': 'AI ინტერვიუს მომზადება',
    'tracker.assessmentBtn': 'დავალების კოპილოტი',
    'tracker.scheduleCalendarBtn': 'კალენდარი + 24სთ მომზადება',
    'tracker.rejectionBtn': 'უარყოფის ანალიზი',
    'tracker.offerBtn': 'შეთავაზება და მოლაპარაკება',
    'interview.title': 'AI ინტერვიუს კოპილოტი',
    'interview.dossier': 'კომპანიის და პოზიციის დოსიე',
    'interview.playbook': 'ეტაპის სტრატეგია',
    'interview.questions': 'სავარაუდო კითხვები და STAR პასუხები',
    'interview.glossary': 'ძირითადი ტერმინოლოგია',
    'interview.followUps': 'სტრატეგიული კითხვები ინტერვიუერისთვის',
    'interview.mockCoach': 'AI სავარჯიშო ინტერვიუ',
    'interview.voiceStart': 'ხმოვანი პასუხის ჩაწერა',
    'interview.voiceStop': 'ჩაწერის შეჩერება',
    'interview.downloadCheatSheet': '1-გვერდიანი PDF შპარგალკა',
    'interview.continuity': 'წინა რაუნდების კონტექსტი',
    'cv.liveMatch': 'ATS თავსებადობა და საკვანძო სიტყვები',
    'cv.abAnalytics': 'CV ვერსიების გამოხმაურების სტატისტიკა',
    'cv.tailoredBtn': 'ვაკანსიაზე მორგებული CV + სამოტივაციო წერილი',
    'profile.linkedinTitle': 'LinkedIn პროფილის ოპტიმიზატორი (EN / ქარ)',
    'profile.linkedinBtn': 'LinkedIn პროფილის ოპტიმიზაცია',
    'profile.telegramTitle': 'Telegram მყისიერი შეტყობინებები',
    'dashboard.weeklyTitle': 'ყოველკვირეული პროგრესი',
    'dashboard.funnelTitle': 'დასაქმების კონვერსიის ძაბრი',
    'plans.title': 'უნარების სამოქმედო გეგმები',
    'discovery.trustVerified': 'სანდო',
    'discovery.trustCaution': 'ყურადღება',
    'discovery.trustGhost': 'რისკი',
  },
};

interface LanguageContextValue {
  lang: AppLanguage;
  setLang: (lang: AppLanguage) => void;
  toggleLang: () => void;
  t: (key: string, fallback?: string) => string;
}

const LanguageContext = createContext<LanguageContextValue>({
  lang: 'en',
  setLang: () => {},
  toggleLang: () => {},
  t: (key, fallback) => TRANSLATIONS.en[key] || fallback || key,
});

export const LanguageProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [lang, setLangState] = useState<AppLanguage>(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved === 'ka' || saved === 'en') return saved;
    } catch {
      // ignore storage errors in restricted environments
    }
    return 'en';
  });

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch {
      // ignore
    }
    if (typeof document !== 'undefined') {
      document.documentElement.lang = lang;
    }
  }, [lang]);

  const value = useMemo<LanguageContextValue>(() => ({
    lang,
    setLang: (next) => setLangState(next),
    toggleLang: () => setLangState((prev) => (prev === 'en' ? 'ka' : 'en')),
    t: (key, fallback) => TRANSLATIONS[lang][key] || TRANSLATIONS.en[key] || fallback || key,
  }), [lang]);

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
};

export const useLanguage = (): LanguageContextValue => useContext(LanguageContext);
