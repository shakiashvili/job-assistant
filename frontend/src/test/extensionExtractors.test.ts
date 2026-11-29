import fs from 'node:fs';
import path from 'node:path';
import { describe, it, expect } from 'vitest';

// Import shared pure CommonJS extractor used by extension/content/content.js
// eslint-disable-next-line @typescript-eslint/no-require-imports
const extractors = require('../../../extension/shared/extractors.js') as {
  detectPortalFromUrl: (host: string, href: string) => string;
  mapAutofillFieldKey: (label: string, name: string, portal: string) => string;
  extractJobContextFromDocument: (doc: Document, loc: { hostname: string; href: string; pathname?: string }) => {
    url: string;
    portal: string;
    job_title: string;
    company_name: string;
    location: string;
    contact_email: string;
    job_description: string;
  };
};

function makeDoc(html: string): Document {
  const parser = new DOMParser();
  return parser.parseFromString(html, 'text/html');
}

describe('Extension shared portal DOM extractors', () => {
  it('extracts Georgian jobs.ge title, employer, and contact email without falling back to Jobs.GE / Jobs', () => {
    const doc = makeDoc(`
      <html>
        <head><title>Jobs.GE - ვაკანსიები</title></head>
        <body>
          <h1>Jobs.GE</h1>
          <div id="job_view">
            <table class="dtable">
              <tr><td class="dtitle">ხარისხის უზრუნველყოფის სპეციალისტი (Junior QA)</td></tr>
              <tr><td>მომწოდებელი: ბანკი ქართუ</td></tr>
              <tr><td>ადგილმდებარეობა: თბილისი</td></tr>
              <tr><td>გამოაგზავნეთ CV მისამართზე <a href="mailto:cv@cartubank.ge">cv@cartubank.ge</a></td></tr>
            </table>
          </div>
        </body>
      </html>
    `);
    const res = extractors.extractJobContextFromDocument(doc, {
      hostname: 'jobs.ge',
      href: 'https://jobs.ge/ge/?view=jobs&id=699001',
    });
    expect(res.portal).toBe('jobs.ge');
    expect(res.job_title).toBe('ხარისხის უზრუნველყოფის სპეციალისტი (Junior QA)');
    expect(res.company_name).toBe('ბანკი ქართუ');
    expect(res.contact_email).toBe('cv@cartubank.ge');
    expect(res.company_name.toLowerCase()).not.toBe('jobs');
  });

  it('extracts hr.ge, headhunter.ge, and linkedin.com job metadata accurately', () => {
    const hrDoc = makeDoc(`
      <html><body>
        <h1 class="vacancy-title">Junior Financial Analyst</h1>
        <a href="/company/tbc-bank">TBC Bank</a>
        <div class="vacancy-description">IFRS, Excel, SQL reporting in Tbilisi.</div>
      </body></html>
    `);
    const hrRes = extractors.extractJobContextFromDocument(hrDoc, {
      hostname: 'www.hr.ge',
      href: 'https://www.hr.ge/announcement/12345',
    });
    expect(hrRes.portal).toBe('hr.ge');
    expect(hrRes.job_title).toBe('Junior Financial Analyst');
    expect(hrRes.company_name).toBe('TBC Bank');

    const hhDoc = makeDoc(`
      <html><body>
        <h1 data-qa="vacancy-title">QA Automation Trainee</h1>
        <span data-qa="vacancy-company-name">EPAM Georgia</span>
        <div data-qa="vacancy-description">Playwright and Python testing.</div>
      </body></html>
    `);
    const hhRes = extractors.extractJobContextFromDocument(hhDoc, {
      hostname: 'tbilisi.headhunter.ge',
      href: 'https://tbilisi.headhunter.ge/vacancy/98765',
    });
    expect(hhRes.portal).toBe('headhunter.ge');
    expect(hhRes.job_title).toBe('QA Automation Trainee');
    expect(hhRes.company_name).toBe('EPAM Georgia');

    const liDoc = makeDoc(`
      <html><body>
        <div class="job-details-jobs-unified-top-card__job-title"><h1>QA Engineer</h1></div>
        <div class="job-details-jobs-unified-top-card__company-name"><a href="#">Bolt</a></div>
        <div id="job-details">Remote QA role with Playwright and REST APIs.</div>
      </body></html>
    `);
    const liRes = extractors.extractJobContextFromDocument(liDoc, {
      hostname: 'www.linkedin.com',
      href: 'https://www.linkedin.com/jobs/view/400112233/',
    });
    expect(liRes.portal).toBe('linkedin.com');
    expect(liRes.job_title).toBe('QA Engineer');
    expect(liRes.company_name).toBe('Bolt');
  });

  it('extracts Greenhouse HTML fixture from backend/tests/fixtures/forms', () => {
    const fixturePath = path.resolve(__dirname, '../../../backend/tests/fixtures/forms/greenhouse_sample.html');
    const html = fs.readFileSync(fixturePath, 'utf-8');
    const doc = makeDoc(html);
    const res = extractors.extractJobContextFromDocument(doc, {
      hostname: 'boards.greenhouse.io',
      href: 'https://boards.greenhouse.io/sampleco/jobs/42',
    });
    expect(res.portal).toBe('greenhouse');
    expect(res.job_title.length).toBeGreaterThan(2);
    expect(res.job_description.length).toBeGreaterThan(20);
  });

  it('extracts Ashby, Workable, SmartRecruiters, BambooHR, Recruitee, and hr.gov.ge plus Georgian autofill fields', () => {
    const ashbyDoc = makeDoc(`<html><body><h1 class="ashby-job-posting-heading">Senior QA Engineer</h1><div class="ashby-job-posting-brief-description">Playwright & CI/CD</div></body></html>`);
    const ashby = extractors.extractJobContextFromDocument(ashbyDoc, {
      hostname: 'jobs.ashbyhq.com',
      href: 'https://jobs.ashbyhq.com/linear/123',
      pathname: '/linear/123',
    });
    expect(ashby.portal).toBe('ashby');
    expect(ashby.job_title).toBe('Senior QA Engineer');
    expect(ashby.company_name).toBe('Linear');

    const workableDoc = makeDoc(`<html><body><h1 data-ui="job-title">Data Analyst</h1><div data-ui="company-name">Hotjar</div><div data-ui="job-description">SQL and Looker</div></body></html>`);
    const workable = extractors.extractJobContextFromDocument(workableDoc, {
      hostname: 'apply.workable.com',
      href: 'https://apply.workable.com/hotjar/j/ABC123/',
    });
    expect(workable.portal).toBe('workable');
    expect(workable.company_name).toBe('Hotjar');

    const srDoc = makeDoc(`<html><body><h1 itemprop="title">Financial Analyst</h1><span itemprop="hiringOrganization">Wise</span><div itemprop="description">IFRS and SQL</div></body></html>`);
    expect(extractors.extractJobContextFromDocument(srDoc, { hostname: 'jobs.smartrecruiters.com', href: 'https://jobs.smartrecruiters.com/Wise/1' }).portal).toBe('smartrecruiters');

    const bambooDoc = makeDoc(`<html><body><h2 class="BambooHR-ATS-Header">Operations Manager</h2><div class="BambooHR-ATS-Description">Remote ops role</div></body></html>`);
    const bamboo = extractors.extractJobContextFromDocument(bambooDoc, { hostname: 'zapier.bamboohr.com', href: 'https://zapier.bamboohr.com/careers/44' });
    expect(bamboo.portal).toBe('bamboohr');
    expect(bamboo.company_name).toBe('Zapier');

    const recDoc = makeDoc(`<html><body><h1 class="job-title">Support Specialist</h1><div class="offer-description">Customer care</div></body></html>`);
    const rec = extractors.extractJobContextFromDocument(recDoc, { hostname: 'miro.recruitee.com', href: 'https://miro.recruitee.com/o/support' });
    expect(rec.portal).toBe('recruitee');
    expect(rec.company_name).toBe('Miro');

    const govDoc = makeDoc(`<html><body><div>თანამდებობის დასახელება: ანალიტიკოსი\nორგანიზაცია: ეკონომიკის სამინისტრო\nადგილმდებარეობა: თბილისი</div></body></html>`);
    const gov = extractors.extractJobContextFromDocument(govDoc, { hostname: 'hr.gov.ge', href: 'https://www.hr.gov.ge/JobProvider/UserOrgVaks/Details/123' });
    expect(gov.portal).toBe('hr.gov.ge');
    expect(gov.job_title).toContain('ანალიტიკოსი');

    expect(extractors.mapAutofillFieldKey('სახელი', 'firstName', 'hr.gov.ge')).toBe('first_name');
    expect(extractors.mapAutofillFieldKey('ელ-ფოსტა', 'email', 'hr.gov.ge')).toBe('email');
    expect(extractors.mapAutofillFieldKey('სამოტივაციო წერილი', 'motivation', 'hr.gov.ge')).toBe('cover_letter');
    expect(extractors.mapAutofillFieldKey('პირადი ნომერი', 'pid', 'hr.gov.ge')).toBe('personal_id_manual');

    // Security regression: content.js must NOT use innerHTML
    const contentJs = fs.readFileSync(path.resolve(__dirname, '../../../extension/content/content.js'), 'utf-8');
    expect(contentJs).not.toContain('.innerHTML');
  });
});
