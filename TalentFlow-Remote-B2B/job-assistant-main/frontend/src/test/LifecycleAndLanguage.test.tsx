import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { LanguageProvider } from '../contexts/LanguageContext';
import { Navbar } from '../components/Navbar';
import { KANBAN_STAGES } from '../components/ApplicationTracker';
import { WeeklyMomentumFunnelWidget } from '../components/GrowthWidgets';
import { DiscoveryFeed } from '../components/DiscoveryFeed';
import * as api from '../services/api';

describe('Bilingual LanguageProvider & 8-Stage Lifecycle', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('switches Navbar and Workspace Menu labels between English and Georgian and persists choice', () => {
    render(
      <LanguageProvider>
        <Navbar
          activeTab="dashboard"
          setActiveTab={vi.fn()}
          backendHealth={{ connected: true, model: 'gemini', mode: 'live' }}
          currentUser={null}
          onOpenAuth={vi.fn()}
          onLogout={vi.fn()}
        />
      </LanguageProvider>
    );

    expect(screen.getAllByText('Tracker').length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole('button', { name: 'ქარ' }));
    expect(screen.getAllByText('ტრეკერი').length).toBeGreaterThan(0);
    expect(window.localStorage.getItem('talentflow_ui_language')).toBe('ka');

    // Open mobile workspace menu drawer and verify Georgian header
    fireEvent.click(screen.getByRole('button', { name: /Toggle navigation menu/i }));
    expect(screen.getByText('სამუშაო სივრცის მენიუ')).toBeInTheDocument();
  });

  it('renders Georgian Conversion Funnel stages and bottleneck message when lang=ka', async () => {
    window.localStorage.setItem('talentflow_ui_language', 'ka');
    vi.spyOn(api, 'fetchWeeklyOS').mockResolvedValue({
      overall_momentum_pct: 60,
      weekly_goals: [
        { key: 'tailored_applications', label: 'Tailored Apps', current: 3, target: 5 },
      ],
      funnel: [
        { stage: 'Applied', stage_key: 'APPLIED', count: 5 },
        { stage: 'HR Screening', stage_key: 'HR_SCREEN', count: 2 },
        { stage: 'Assessment / Case', stage_key: 'ASSESSMENT', count: 1 },
        { stage: 'Technical / Role', stage_key: 'TECH_INTERVIEW', count: 1 },
        { stage: 'Final Round', stage_key: 'FINAL_INTERVIEW', count: 0 },
        { stage: 'Offer', stage_key: 'OFFER', count: 0 },
      ],
      bottleneck: {
        stage: 'Discovery & Tailoring',
        key: 'discovery_tailoring',
        message: 'Start with 5 tailored applications.',
      },
    });

    render(
      <LanguageProvider>
        <WeeklyMomentumFunnelWidget onGoTracker={vi.fn()} />
      </LanguageProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('გაგზავნილი')).toBeInTheDocument();
    });
    expect(screen.getByText('HR გასაუბრება')).toBeInTheDocument();
    expect(screen.getByText('დავალება / ქეისი')).toBeInTheDocument();
    expect(screen.getByText('ტექნიკური / პროფილური')).toBeInTheDocument();
    expect(screen.getByText('ფინალური ეტაპი')).toBeInTheDocument();
    expect(screen.getByText('შეთავაზება')).toBeInTheDocument();
    expect(screen.getByText(/აღმოჩენა და მორგება/)).toBeInTheDocument();
  });

  it('renders Georgian Zero-CV onboarding empty state and all 23 grouped portals in DiscoveryFeed', () => {
    window.localStorage.setItem('talentflow_ui_language', 'ka');
    render(
      <LanguageProvider>
        <DiscoveryFeed
          candidateProfile={null}
          visibleJobs={[]}
          profileUploaded={false}
          requiresProfile={true}
          onOpenProfileVault={vi.fn()}
          isScraping={false}
          selectedPortalFilter="ALL"
          onSelectPortalFilter={vi.fn()}
          dbStatusFilter="ALL"
          onSelectStatusFilter={vi.fn()}
          scrapeStats={null}
          preparedEmailPkg={null}
          onDismissEmailPkg={vi.fn()}
          draftingJobId={null}
          onRunScrapers={vi.fn()}
          onUploadClick={vi.fn()}
          onSelectJob={vi.fn()}
          onDraftInGmail={vi.fn()}
        />
      </LanguageProvider>
    );

    expect(screen.getByText(/ატვირთეთ თქვენი CV ან შეავსეთ პროფილი, რომ AI-მ მოიძიოს/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /პროფილის საცავის გახსნა/ })).toBeInTheDocument();
    expect(screen.getByText(/პორტალები \(23\)/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'studentjob.ge' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'ashbyhq.com' })).toBeInTheDocument();
  });

  it('exposes all 8 hiring lifecycle stages in KANBAN_STAGES', () => {
    expect(KANBAN_STAGES).toEqual([
      'Discovered',
      'Applied',
      'HR Screening',
      'Assessment / Case',
      'Technical / Role Interview',
      'Cultural Fit / Final Round',
      'Offer',
      'Rejected',
    ]);
  });
});
