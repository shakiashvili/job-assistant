import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { LanguageProvider, useLanguage } from '../../contexts/LanguageContext';
import { InterviewPrepModal } from '../InterviewPrepModal';
import { CVLiveMatchAndABPanel } from '../GrowthWidgets';
import * as api from '../../services/api';

vi.mock('../../services/api', async () => {
  const actual = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...actual,
    prepareInterview: vi.fn(),
    fetchApplicationInterviews: vi.fn().mockResolvedValue([]),
    fetchCvAbAnalytics: vi.fn(),
  };
});

const LangProbe: React.FC = () => {
  const { lang, setLang, t } = useLanguage();
  return (
    <div>
      <span data-testid="lang">{lang}</span>
      <span data-testid="matching">{t('dashboard.matchingJobs')}</span>
      <span data-testid="draft">{t('tracker.draftMail')}</span>
      <button type="button" onClick={() => setLang('ka')}>
        Switch KA
      </button>
    </div>
  );
};

describe('Critical Frontend Regression Fixes', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
  });

  it('switches UI strings cleanly between English and Georgian (ქართული)', () => {
    render(
      <LanguageProvider>
        <LangProbe />
      </LanguageProvider>
    );
    expect(screen.getByTestId('matching').textContent).toBe('Matching Jobs');
    expect(screen.getByTestId('draft').textContent).toBe('Draft Mail');
    fireEvent.click(screen.getByText('Switch KA'));
    expect(screen.getByTestId('matching').textContent).toBe('შესაბამისი ვაკანსიები');
    expect(screen.getByTestId('draft').textContent).toBe('წერილის დრაფტი');
  });

  it('renders InterviewPrepModal safely when backend returns {question} objects instead of strings', async () => {
    (api.prepareInterview as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
      round_id: 10,
      application_id: 'app-1',
      company_name: 'TBC Bank',
      job_title: 'QA Engineer',
      round_type: 'HR_SCREEN',
      status: 'SCHEDULED',
      company_intel: 'Leading Georgian bank.',
      predicted_questions: [
        {
          id: 1,
          category: 'Technical',
          question: { question: 'How do you design API regression suites?' } as unknown as string,
          star_strategy: { situation: 'S', task: 'T', action: 'A', result: 'R' },
        },
      ],
      follow_up_questions: [
        { question: 'What does success look like in the first 90 days?' } as unknown as string,
      ],
      prep_plan: [{ step: 'Review API architecture notes' } as unknown as string],
      candidate_notes: '',
    });

    render(
      <LanguageProvider>
        <InterviewPrepModal
          isOpen={true}
          onClose={() => {}}
          appId="app-1"
          companyName="TBC Bank"
          jobTitle="QA Engineer"
        />
      </LanguageProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('How do you design API regression suites?')).toBeTruthy();
      expect(screen.getByText('What does success look like in the first 90 days?')).toBeTruthy();
      expect(screen.getByText('Review API architecture notes')).toBeTruthy();
    });
  });

  it('makes CV A/B Callback Analytics rows clickable and triggers onSelectVersion', async () => {
    (api.fetchCvAbAnalytics as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
      total_applications: 5,
      best_performing: { cv_version_id: 42, label: 'Tailored QA v2', applications: 5, callback_rate_pct: 60 },
      variants: [
        { cv_version_id: 42, label: 'Tailored QA v2', applications: 5, callbacks: 3, callback_rate_pct: 60 },
      ],
    });
    const onSelect = vi.fn();

    render(
      <LanguageProvider>
        <CVLiveMatchAndABPanel versionId={1} liveText="Playwright Python" onSelectVersion={onSelect} />
      </LanguageProvider>
    );

    const rowBtn = await screen.findByRole('button', { name: /Tailored QA v2/i });
    fireEvent.click(rowBtn);
    expect(onSelect).toHaveBeenCalledWith(42);
  });
});
