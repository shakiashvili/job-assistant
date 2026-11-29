import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { LanguageProvider } from '../contexts/LanguageContext';
import { Navbar } from '../components/Navbar';
import { KANBAN_STAGES } from '../components/ApplicationTracker';

describe('Bilingual LanguageProvider & 8-Stage Lifecycle', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('switches Navbar labels between English and Georgian and persists choice', () => {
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
