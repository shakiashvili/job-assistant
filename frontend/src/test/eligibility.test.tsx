import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EligibilityReview } from '../components/EligibilityReview';
import type { DbJobPosting } from '../types';
import { apiJson } from '../services/api';

vi.mock('../services/api', () => ({ apiJson: vi.fn() }));

describe('Eligibility review', () => {
  it('compares pasted terms while retaining the source', async () => {
    const user = userEvent.setup();
    const job = { title: 'Tester', reason_codes: ['GEORGIA_UNCONFIRMED'], evidence: ['Remote EMEA'] } as DbJobPosting;
    render(<EligibilityReview job={job} ka={false} />);
    await user.click(screen.getByText(/Georgia eligibility unconfirmed/));
    await user.type(screen.getByLabelText(/Paste description/), 'Remote contractor worldwide');
    vi.mocked(apiJson).mockResolvedValue({ b2b_ready: true, georgia_eligible: true });
    await user.click(screen.getByRole('button', { name: 'Compare without saving' }));
    expect(await screen.findByText(/Pasted description.*Georgia eligible/)).toBeVisible();
    expect(screen.getByText('Remote EMEA')).toBeVisible();
    expect(apiJson).toHaveBeenCalledWith('/jobs/review-description', {
      method: 'POST', body: { title: 'Tester', description: 'Remote contractor worldwide' },
    });
  });
});
