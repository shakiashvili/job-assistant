import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { LanguageProvider } from '../contexts/LanguageContext';
import { B2BMarketHub } from '../components/B2BMarketHub';
import { DiscoveryFeed } from '../components/DiscoveryFeed';
import { InterviewPrepModal } from '../components/InterviewPrepModal';
import * as api from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api');
  return {
    ...actual,
    calculateB2BTax: vi.fn(),
    fetchTimezoneMatrix: vi.fn(),
    fetchGroundTruth: vi.fn(),
    fetchLinkedInBooleanQueries: vi.fn(),
    prepareInterview: vi.fn(),
  };
});

describe('Product Completeness Workflows (Boolean/X-Ray Hub & Interview Prep Dossier/Rubric)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.calculateB2BTax).mockResolvedValue({
      input_amount: 3000,
      currency: 'USD',
      billing_period: 'monthly',
      fx_to_gel: 2.75,
      fx_source: 'NBG',
      gross_monthly_gel: 8250,
      gross_annual_gel: 99000,
      ie_small_business_tax_rate_pct: 1,
      ie_small_business_tax_gel: 82.5,
      transfer_fee_gel: 41.25,
      net_monthly_gel_b2b: 8126.25,
      net_monthly_usd_b2b: 2955,
      labor_contract_tax_rate_pct: 21.6,
      net_monthly_gel_labor: 6468,
      monthly_savings_vs_labor_gel: 1658.25,
      annual_savings_vs_labor_gel: 19899,
      threshold_500k_gel: 500000,
      projected_12m_revenue_gel: 99000,
      exceeds_500k_threshold: false,
      threshold_warning: '',
      article_90_note: 'Article 90 note',
    } as any);
    vi.mocked(api.fetchTimezoneMatrix).mockResolvedValue({
      tbilisi_shift: '12:00 - 20:00',
      regions: [],
    } as any);
    vi.mocked(api.fetchGroundTruth).mockResolvedValue({
      candidate: { headline: 'Backend Python Developer' },
    } as any);
    vi.mocked(api.fetchLinkedInBooleanQueries).mockResolvedValue({
      requires_profile: false,
      target_role: 'Backend Python Developer',
      queries: [
        {
          id: 'linkedin_georgia_local',
          strategy: 'georgia_local',
          label: 'LinkedIn Tbilisi / Georgia — Onsite, Hybrid & Local Remote',
          region: 'Tbilisi, Georgia',
          geo_id: '106315325',
          employment_types: ['FULL_TIME', 'CONTRACT_B2B'],
          f_jt: 'F,C',
          f_wt: '1,2,3',
          experience_filter: '2,3',
          experience_label: 'Entry & Associate',
          boolean_query: '("Backend Python Developer")',
          search_url: 'https://www.linkedin.com/jobs/search/?keywords=python',
          guest_api_url: 'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search',
        },
        {
          id: 'linkedin_us_global_b2b',
          remote_b2b: true,
          strategy: 'us_global_b2b',
          label: 'LinkedIn US / Global — Remote B2B, Independent Contractor & EOR/Deel',
          region: 'Worldwide / US Remote B2B',
          geo_id: '92000000',
          employment_types: ['CONTRACT_B2B', 'FREELANCE'],
          f_jt: 'C',
          f_wt: '2',
          experience_filter: '2,3',
          experience_label: 'Entry & Associate',
          boolean_query: '("Backend Python Developer") AND "remote" AND ("B2B" OR "contractor")',
          search_url: 'https://www.linkedin.com/jobs/search/?keywords=b2b',
          guest_api_url: 'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search',
        },
      ],
      xray_queries: [
        {
          id: 'xray_greenhouse_remote',
          remote_b2b: true,
          strategy: 'eu_emea_remote',
          label: 'X-Ray: Greenhouse ATS Boards (Remote EU / EMEA)',
          xray_query: 'site:boards.greenhouse.io ("Backend Python Developer") "remote" "contractor" -hybrid -onsite',
          search_url: 'https://www.google.com/search?q=site:boards.greenhouse.io',
        },
      ],
      georgian_portal_urls: [{ portal: 'jobs.ge', url: 'https://jobs.ge/ge/?page=1&cid=6' }],
    });
    vi.mocked(api.prepareInterview).mockResolvedValue({
      round_id: 11,
      round_type: 'HR_SCREEN',
      status: 'SCHEDULED',
      candidate_notes: '',
      company_intel: 'CloudPay EU builds European payment rails.',
      company_dossier: {
        company_history: 'Founded in Berlin to modernize B2B payouts.',
        business_model: 'SaaS transaction platform for EU fintechs.',
        role_expectations: ['Own Python API reliability', 'Collaborate async across CET/UTC+4'],
        stage_playbook: ['Prepare 60-second pitch'],
        red_flags_to_watch: ['Unclear B2B contract terms'],
      },
      predicted_questions: [
        {
          id: 1,
          category: 'HR Screening',
          question: 'How do you handle remote collaboration from Georgia (UTC+4) and B2B contracts?',
          star_strategy: { situation: 'Tbilisi UTC+4', task: 'Align overlap', action: 'B2B setup', result: 'Smooth fit' },
        },
      ],
      technical_glossary: [{ term: 'FastAPI', definition: 'Modern Python async API framework.' }],
      follow_up_questions: ['What does 90-day success look like?'],
      mock_progress: {
        answered_count: 1,
        total_questions: 1,
        evaluations: [
          {
            question_id: 1,
            relevance_score: 85,
            score_out_of_10: 8.5,
            rubric_scores: {
              technical_accuracy: 88,
              star_completeness: 82,
              clarity: 86,
              conciseness: 84,
            },
            star_coverage: { situation: true, task: true, action: true, result: true },
            missing_points: [],
            improvement_suggestions: ['Highlight concrete CET overlap hours.'],
            stronger_rewrite: 'Strong grounded rewrite sample.',
          },
        ],
      },
    } as any);
  });

  it('B2BMarketHub displays 4 search strategy tabs, Google X-Ray cards, Georgian portals, and Quick Import URL', async () => {
    render(
      <LanguageProvider>
        <B2BMarketHub />
      </LanguageProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/LinkedIn Boolean & Google X-Ray Search Hub/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/1\. Tbilisi \/ Georgia/i)).toBeInTheDocument();
    expect(screen.getByText(/2\. Remote EU \/ EMEA/i)).toBeInTheDocument();
    expect(screen.getByText(/3\. Remote US \/ Global B2B/i)).toBeInTheDocument();
    expect(screen.getByText(/4\. Part-Time \/ Freelance/i)).toBeInTheDocument();
    expect(screen.getByText(/X-Ray: Greenhouse ATS Boards/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Remote B2B only' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByText(/Onsite, Hybrid & Local Remote/i)).toBeNull();
    expect(screen.getByText(/LinkedIn US \/ Global — Remote B2B/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'All 4 Strategies' }));
    expect(screen.getByText(/Onsite, Hybrid & Local Remote/i)).toBeInTheDocument();
    expect(screen.getByText(/Open in Google X-Ray/i)).toBeInTheDocument();
    expect(screen.getByText(/Import & AI Score/i)).toBeInTheDocument();
  });

  it('InterviewPrepModal renders backend company_dossier keys and Mock Coach /10 + /100 rubric scores', async () => {
    render(
      <LanguageProvider>
        <InterviewPrepModal
          isOpen
          onClose={() => {}}
          appId="app-1"
          companyName="CloudPay EU"
          jobTitle="Backend Python Engineer"
          initialRoundType="HR_SCREEN"
        />
      </LanguageProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/SaaS transaction platform for EU fintechs\./i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Own Python API reliability/i)).toBeInTheDocument();
    expect(screen.getByText(/Unclear B2B contract terms/i)).toBeInTheDocument();

    const mockTabBtn = screen.getByRole('button', { name: /Mock Interview/i });
    fireEvent.click(mockTabBtn);
    await waitFor(() => {
      expect(screen.getByText(/8\.5\/10/i)).toBeInTheDocument();
      expect(screen.getByText(/88\/100/i)).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Listen to Question/i })).toBeInTheDocument();
    expect(screen.getByText(/Live STAR Signals:/i)).toBeInTheDocument();
    expect(screen.getByText(/Fillers:/i)).toBeInTheDocument();
    expect(api.prepareInterview).toHaveBeenCalled();
  });

  it('DiscoveryFeed exposes Active <=30d Ghost-Hidden badge and Junior / Middle / Junior+Middle quick filters', () => {
    const onAdvancedFiltersChange = vi.fn();
    render(
      <LanguageProvider>
        <DiscoveryFeed
          candidateProfile={{ headline: 'Python Developer', primary_role: 'Python Developer' }}
          visibleJobs={[]}
          profileUploaded={true}
          requiresProfile={false}
          isScraping={false}
          selectedPortalFilter="ALL"
          onSelectPortalFilter={() => {}}
          dbStatusFilter="ALL"
          onSelectStatusFilter={() => {}}
          scrapeStats={null}
          preparedEmailPkg={null}
          onDismissEmailPkg={() => {}}
          draftingJobId={null}
          onRunScrapers={() => {}}
          onUploadClick={() => {}}
          onSelectJob={() => {}}
          onDraftInGmail={() => {}}
          advancedFilters={{}}
          onAdvancedFiltersChange={onAdvancedFiltersChange}
        />
      </LanguageProvider>
    );

    expect(screen.getByText(/Active ≤30d · Ghost Hidden/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^Junior$/i }));
    expect(onAdvancedFiltersChange).toHaveBeenCalledWith({ experience_level: 'junior' });
    fireEvent.click(screen.getByRole('button', { name: /^Middle$/i }));
    expect(onAdvancedFiltersChange).toHaveBeenCalledWith({ experience_level: 'middle' });
    fireEvent.click(screen.getByRole('button', { name: /^Junior \+ Middle$/i }));
    expect(onAdvancedFiltersChange).toHaveBeenCalledWith({ experience_level: 'junior_mid' });
    fireEvent.click(screen.getByRole('button', { name: /^Lead \/ Principal\+$/i }));
    expect(onAdvancedFiltersChange).toHaveBeenCalledWith({ experience_level: 'lead' });
  });
});
