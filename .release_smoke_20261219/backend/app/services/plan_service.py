from collections import Counter
import copy
import json
import logging
from typing import List, Dict, Any, Optional
from urllib.parse import quote_plus
from sqlmodel import Session, select
from sqlalchemy.orm.attributes import flag_modified

from ..db.models import User, SkillActionPlan, CandidateProfile, JobPosting
from ..db.profile_repository import profile_repository
from ..services.gemini_service import gemini_service
from ..services.matcher_service import matcher_service, skills_match_token

logger = logging.getLogger(__name__)


_NON_TECH_SECTOR_RESOURCES: Dict[str, Dict[str, Any]] = {
    "finance_accounting": {
        "category": "FINANCE_ACCOUNTING",
        "docs_url": "https://www.ifrs.org/issued-standards/list-of-standards/",
        "ge_resource": ("SARAS / RS.ge Accounting & Tax Guides", "https://saras.gov.ge/"),
        "article_source": "Corporate Finance Institute",
        "article_url_tpl": "https://corporatefinanceinstitute.com/resources/?s={q}",
        "secondary_source": "Revenue Service (RS.ge)",
        "secondary_url": "https://www.rs.ge/",
        "deliverable": "Prepare a structured financial reconciliation model, IFRS/tax compliance checklist, and executive summary memo.",
    },
    "banking_insurance": {
        "category": "BANKING_INSURANCE",
        "docs_url": "https://www.nbg.gov.ge/",
        "ge_resource": ("National Bank of Georgia (NBG) Regulatory Portal", "https://www.nbg.gov.ge/"),
        "article_source": "Corporate Finance Institute",
        "article_url_tpl": "https://corporatefinanceinstitute.com/resources/?s={q}",
        "secondary_source": "Coursera Banking & Risk",
        "secondary_url": "https://www.coursera.org/search?query={q}",
        "deliverable": "Compile a credit risk assessment rubric, KYC/AML compliance checklist, and client portfolio case brief.",
    },
    "legal_compliance": {
        "category": "LEGAL_PUBLIC",
        "docs_url": "https://matsne.gov.ge/",
        "ge_resource": ("Legislative Herald of Georgia (matsne.gov.ge)", "https://matsne.gov.ge/"),
        "article_source": "Coursera Legal Studies",
        "article_url_tpl": "https://www.coursera.org/search?query={q}",
        "secondary_source": "Civil Service Bureau (hr.gov.ge)",
        "secondary_url": "https://www.hr.gov.ge/",
        "deliverable": "Draft a structured legal compliance memo, contract redline checklist, and statutory reference brief.",
    },
    "public_sector": {
        "category": "PUBLIC_ADMIN",
        "docs_url": "https://matsne.gov.ge/",
        "ge_resource": ("Legislative Herald of Georgia (matsne.gov.ge)", "https://matsne.gov.ge/"),
        "article_source": "OECD Public Governance",
        "article_url_tpl": "https://www.oecd.org/en/search.html?q={q}",
        "secondary_source": "Civil Service Portal (hr.gov.ge)",
        "secondary_url": "https://www.hr.gov.ge/",
        "deliverable": "Write a policy analysis brief with verifiable regulatory citations and stakeholder impact assessment.",
    },
    "healthcare_medical": {
        "category": "HEALTHCARE",
        "docs_url": "https://www.who.int/",
        "ge_resource": ("Ministry of Health of Georgia (moh.gov.ge)", "https://www.moh.gov.ge/"),
        "article_source": "PubMed Clinical Literature",
        "article_url_tpl": "https://pubmed.ncbi.nlm.nih.gov/?term={q}",
        "secondary_source": "Coursera Health Sciences",
        "secondary_url": "https://www.coursera.org/search?query={q}",
        "deliverable": "Document an evidence-based clinical protocol checklist and patient-safety quality review note.",
    },
    "pharmacy_biotech": {
        "category": "PHARMACY_BIOTECH",
        "docs_url": "https://www.who.int/teams/regulation-prequalification",
        "ge_resource": ("Ministry of Health / Pharmacy Regulation (moh.gov.ge)", "https://www.moh.gov.ge/"),
        "article_source": "PubMed Pharmacology",
        "article_url_tpl": "https://pubmed.ncbi.nlm.nih.gov/?term={q}",
        "secondary_source": "Coursera Biotech & Pharma",
        "secondary_url": "https://www.coursera.org/search?query={q}",
        "deliverable": "Create a GMP/GDP compliance reference sheet, pharmacovigilance checklist, and SOP summary.",
    },
    "logistics_supply_chain": {
        "category": "LOGISTICS",
        "docs_url": "https://www.ascm.org/learning-development/",
        "ge_resource": ("Revenue Service Customs & Trade (rs.ge)", "https://www.rs.ge/"),
        "article_source": "Coursera Supply Chain",
        "article_url_tpl": "https://www.coursera.org/search?query={q}",
        "secondary_source": "ASCM Operations Guides",
        "secondary_url": "https://www.ascm.org/",
        "deliverable": "Build an Incoterms shipment tracking template, inventory KPI sheet, and route-cost optimization case study.",
    },
    "hospitality_travel": {
        "category": "HOSPITALITY_TOURISM",
        "docs_url": "https://www.unwto.org/",
        "ge_resource": ("Georgian National Tourism Administration", "https://gnta.ge/"),
        "article_source": "Coursera Hospitality",
        "article_url_tpl": "https://www.coursera.org/search?query={q}",
        "secondary_source": "UN Tourism Resources",
        "secondary_url": "https://www.unwto.org/",
        "deliverable": "Design a guest-experience SOP, service recovery playbook, and revenue/occupancy tracker.",
    },
    "aviation_tourism": {
        "category": "AVIATION_TOURISM",
        "docs_url": "https://www.iata.org/en/training/",
        "ge_resource": ("Georgian Civil Aviation / Tourism Resources", "https://gnta.ge/"),
        "article_source": "Coursera Travel & Aviation",
        "article_url_tpl": "https://www.coursera.org/search?query={q}",
        "secondary_source": "IATA Training Guides",
        "secondary_url": "https://www.iata.org/en/training/",
        "deliverable": "Prepare an itinerary & operations checklist, passenger-service escalation SOP, and booking workflow summary.",
    },
    "marketing_pr": {
        "category": "MARKETING",
        "docs_url": "https://skillshop.exceedlms.com/student/catalog",
        "ge_resource": ("Google Digital Garage & Skillshop", "https://skillshop.exceedlms.com/student/catalog"),
        "article_source": "HubSpot Academy",
        "article_url_tpl": "https://academy.hubspot.com/courses?query={q}",
        "secondary_source": "Coursera Marketing",
        "secondary_url": "https://www.coursera.org/search?query={q}",
        "deliverable": "Publish a campaign strategy brief with audience funnel metrics, channel KPIs, and content calendar.",
    },
    "media_design": {
        "category": "MEDIA_DESIGN",
        "docs_url": "https://help.figma.com/hc/en-us",
        "ge_resource": ("Design & Creative Systems Hub", "https://www.coursera.org/search?query={q}"),
        "article_source": "Nielsen Norman Group",
        "article_url_tpl": "https://www.nngroup.com/search/?q={q}",
        "secondary_source": "Coursera Design & Media",
        "secondary_url": "https://www.coursera.org/search?query={q}",
        "deliverable": "Assemble a portfolio case study documenting brief, visual/editorial iterations, and final deliverable.",
    },
    "engineering_construction": {
        "category": "ENGINEERING",
        "docs_url": "https://www.coursera.org/search?query={q}",
        "ge_resource": ("Engineering & Technical Standards Reference", "https://matsne.gov.ge/"),
        "article_source": "Khan Academy Engineering",
        "article_url_tpl": "https://www.khanacademy.org/search?page_search_query={q}",
        "secondary_source": "Coursera Engineering",
        "secondary_url": "https://www.coursera.org/search?query={q}",
        "deliverable": "Produce a technical specification sheet, bill-of-quantities/safety checklist, and project review report.",
    },
    "agriculture_food": {
        "category": "AGRICULTURE_FOOD",
        "docs_url": "https://www.fao.org/home/en",
        "ge_resource": ("National Food Agency of Georgia (nfa.gov.ge)", "https://nfa.gov.ge/"),
        "article_source": "FAO Knowledge Repository",
        "article_url_tpl": "https://www.fao.org/search/en/?q={q}",
        "secondary_source": "Coursera Food & Agriculture",
        "secondary_url": "https://www.coursera.org/search?query={q}",
        "deliverable": "Create a HACCP food-safety hazard checklist, quality audit log, and seasonal yield plan.",
    },
    "education_teaching": {
        "category": "EDUCATION",
        "docs_url": "https://www.khanacademy.org/",
        "ge_resource": ("Ministry of Education & Science (mes.gov.ge)", "https://mes.gov.ge/"),
        "article_source": "Coursera Teaching & Pedagogy",
        "article_url_tpl": "https://www.coursera.org/search?query={q}",
        "secondary_source": "Khan Academy Educator Guides",
        "secondary_url": "https://www.khanacademy.org/",
        "deliverable": "Design a structured lesson syllabus, rubric assessment sheet, and interactive student activity pack.",
    },
    "sales_bd": {
        "category": "SALES_BD",
        "docs_url": "https://academy.hubspot.com/",
        "ge_resource": ("HubSpot Sales & CRM Academy", "https://academy.hubspot.com/"),
        "article_source": "Coursera Sales & Negotiation",
        "article_url_tpl": "https://www.coursera.org/search?query={q}",
        "secondary_source": "HubSpot Resources",
        "secondary_url": "https://academy.hubspot.com/",
        "deliverable": "Build a B2B discovery script, pipeline qualification scorecard, and objection-handling playbook.",
    },
    "customer_service": {
        "category": "CUSTOMER_SERVICE",
        "docs_url": "https://training.zendesk.com/",
        "ge_resource": ("Customer Support & CRM Playbooks", "https://academy.hubspot.com/"),
        "article_source": "Coursera Customer Experience",
        "article_url_tpl": "https://www.coursera.org/search?query={q}",
        "secondary_source": "Zendesk CX Guides",
        "secondary_url": "https://www.zendesk.com/blog/",
        "deliverable": "Compile a multi-channel SLA escalation matrix, ticket response templates (EN/KA), and CSAT review guide.",
    },
    "hr_recruiting": {
        "category": "HR_PEOPLE",
        "docs_url": "https://www.shrm.org/topics-tools",
        "ge_resource": ("Georgian Labor Code (matsne.gov.ge)", "https://matsne.gov.ge/"),
        "article_source": "Coursera HR & Recruiting",
        "article_url_tpl": "https://www.coursera.org/search?query={q}",
        "secondary_source": "SHRM Knowledge Center",
        "secondary_url": "https://www.shrm.org/",
        "deliverable": "Build a structured competency interview scorecard, onboarding checklist, and labor-compliance guide.",
    },
}


def _detect_plan_sector(skill_name: str, role: str) -> str:
    combined = f"{role} {skill_name}".lower()
    if any(k in combined for k in ("ifrs", "accounting", "accountant", "ბუღალტ", "ფასს", "tax", "საგადასახადო", "audit", "აუდიტ", "finance", "ფინანს", "oris", "ორისი", "1c", "budget")):
        return "finance_accounting"
    if any(k in combined for k in ("bank", "საბანკო", "credit", "კრედიტ", "insurance", "დაზღვევ", "kyc", "aml", "underwrit")):
        return "banking_insurance"
    if any(k in combined for k in ("law", "legal", "lawyer", "იურისტ", "სამართალ", "compliance", "contract", "matsne")):
        return "legal_compliance"
    if any(k in combined for k in ("public sector", "civil service", "policy", "საჯარო", "სამინისტრო", "მუნიციპალ")):
        return "public_sector"
    if any(k in combined for k in ("pharmac", "ფარმაც", "gmp", "gdp", "biotech", "molecular")):
        return "pharmacy_biotech"
    if any(k in combined for k in ("doctor", "nurse", "clinical", "medical", "healthcare", "ექიმ", "ექთან", "სამედიცინო")):
        return "healthcare_medical"
    if any(k in combined for k in ("logistics", "supply chain", "incoterms", "freight", "customs", "ლოჯისტიკ", "საბაჟო", "sap scm")):
        return "logistics_supply_chain"
    if any(k in combined for k in ("aviation", "airline", "flight", "tour operator", "tourism", "ავიაცი", "ტურიზმ")):
        return "aviation_tourism"
    if any(k in combined for k in ("hotel", "hospitality", "reception", "front desk", "horeca", "სასტუმრო")):
        return "hospitality_travel"
    if any(k in combined for k in ("marketing", "seo", "smm", "google ads", "pr ", "მარკეტინგ", "რეკლამ")):
        return "marketing_pr"
    if any(k in combined for k in ("figma", "graphic", "ui/ux", "illustrator", "photoshop", "journalis", "video edit", "დიზაინ", "ჟურნალ")):
        return "media_design"
    if any(k in combined for k in ("autocad", "revit", "civil engineer", "construction", "architect", "მშენებლ", "ინჟინერ", "არქიტექტ")):
        return "engineering_construction"
    if any(k in combined for k in ("agronom", "agriculture", "food safety", "haccp", "viticulture", "აგრონომ", "სურსათ")):
        return "agriculture_food"
    if any(k in combined for k in ("teacher", "tutor", "pedagog", "curriculum", "მასწავლებელ", "პედაგოგ", "ლექტორ")):
        return "education_teaching"
    if any(k in combined for k in ("sales", "b2b", "account executive", "გაყიდვ")):
        return "sales_bd"
    if any(k in combined for k in ("customer", "call center", "support", "zendesk", "მხარდაჭერ", "ოპერატორ")):
        return "customer_service"
    if any(k in combined for k in ("hr ", "human resource", "recruit", "talent acquisition", "ადამიანური რესურს")):
        return "hr_recruiting"
    return "tech"


def _default_docs_url(skill: str, role: str = "Specialist") -> str:
    low = skill.lower()
    known = {
        "playwright": "https://playwright.dev/docs/intro",
        "cypress": "https://docs.cypress.io/guides/overview/why-cypress",
        "docker": "https://docs.docker.com/get-started/",
        "k6": "https://k6.io/docs/",
        "typescript": "https://www.typescriptlang.org/docs/",
        "graphql": "https://graphql.org/learn/",
        "appium": "https://appium.io/docs/en/latest/",
        "python": "https://docs.python.org/3/tutorial/",
        "sql": "https://www.postgresql.org/docs/current/tutorial.html",
        "kubernetes": "https://kubernetes.io/docs/tutorials/",
        "github actions": "https://docs.github.com/en/actions",
        "selenium": "https://www.selenium.dev/documentation/",
        "pytest": "https://docs.pytest.org/en/stable/",
        "ifrs": "https://www.ifrs.org/issued-standards/list-of-standards/",
        "excel": "https://support.microsoft.com/en-us/excel",
        "power bi": "https://learn.microsoft.com/en-us/power-bi/",
        "haccp": "https://www.fao.org/food-safety/en/",
        "autocad": "https://help.autodesk.com/view/ACD/ENU/",
        "figma": "https://help.figma.com/hc/en-us",
    }
    for k, url in known.items():
        if k in low:
            return url
    sector = _detect_plan_sector(skill, role)
    if sector in _NON_TECH_SECTOR_RESOURCES:
        return str(_NON_TECH_SECTOR_RESOURCES[sector]["docs_url"]).replace("{q}", quote_plus(skill))
    return f"https://www.coursera.org/search?query={quote_plus(skill)}"


def _build_dynamic_skill_roadmap(skill_name: str, role: str = "Specialist") -> Dict[str, Any]:
    """
    Multi-sector dynamic fallback roadmap generator when Gemini/Search API is offline:
    builds a structured 7-day learning plan with domain-appropriate authoritative docs,
    Georgian/international portals, YouTube Tutorials, and practical case deliverables.
    """
    sector = _detect_plan_sector(skill_name, role)
    sector_cfg = _NON_TECH_SECTOR_RESOURCES.get(sector)
    q = quote_plus(skill_name)
    docs_url = _default_docs_url(skill_name, role=role)
    yt_q = quote_plus(f"{skill_name} practical training tutorial")
    yt_deep_q = quote_plus(f"{skill_name} complete course guide")

    if sector_cfg:
        ge_label, ge_url_tpl = sector_cfg["ge_resource"]
        art_source = str(sector_cfg["article_source"])
        art_url = str(sector_cfg["article_url_tpl"]).replace("{q}", q)
        sec_source = str(ge_label or sector_cfg["secondary_source"])
        sec_url = str(ge_url_tpl or sector_cfg["secondary_url"]).replace("{q}", q)
        deliverable = str(sector_cfg["deliverable"])
        steps = [
            ("Core Standards & Terminology", f"Review foundational {skill_name} principles, standards, and workflows relevant to {role}."),
            ("Regulatory & Industry Framework", f"Study official guidelines ({ge_label}) and map core {skill_name} requirements."),
            ("Practical Case Exercises", f"Complete 3 realistic {skill_name} scenarios reflecting day-to-day {role} responsibilities."),
            ("Error Detection & Quality Control", f"Practice spotting common {skill_name} compliance/calculation/process errors and resolving edge cases."),
            ("Real-World Tooling & Templates", f"Build reusable {skill_name} checklists, worksheets, or templates for repeatable execution."),
            ("Stakeholder Reporting & Review", f"Summarize {skill_name} findings clearly for managers, clients, or auditors."),
            ("Portfolio Case Deliverable", f"{deliverable} Demonstrate verified {skill_name} readiness."),
        ]
        category = str(sector_cfg["category"])
    else:
        art_source = "Official & Community Guides"
        art_url = f"https://www.coursera.org/search?query={q}"
        sec_source = "Medium Technical Guides"
        sec_url = f"https://medium.com/search?q={quote_plus(skill_name + ' best practices')}"
        steps = [
            ("Setup & Core Concepts", f"Configure {skill_name} locally and walk through official quickstart exercises."),
            ("Core Workflows & Mastery", f"Build 3 foundational {skill_name} examples tailored to {role} real-world scenarios."),
            ("Error Handling & Edge Cases", f"Practice debugging failures, inspecting logs, and validating negative edge cases in {skill_name}."),
            ("Real Dataset / API Integration", f"Connect {skill_name} with a staging dataset, REST endpoint, or sandbox workflow."),
            ("Automation & Repeatable Workflows", f"Automate a repeatable {skill_name} checklist or pipeline step ready for peer review."),
            ("Performance, Security & Quality Review", f"Audit {skill_name} outputs against industry benchmarks and troubleshoot bottlenecks."),
            ("Portfolio Deliverable & Documentation", f"Publish a clean portfolio project or technical case study showcasing verified {skill_name} competence."),
        ]
        low = skill_name.lower()
        category = (
            "DEVOPS" if any(k in low for k in ("docker", "kubernetes", "ci", "aws", "cloud"))
            else ("API" if any(k in low for k in ("api", "graphql", "postman", "sql")) else "CORE_GAP")
        )

    milestones = []
    for idx, (stage, task_desc) in enumerate(steps, start=1):
        yt_list = [
            {
                "title": f"{skill_name}: {stage} (Video Walkthrough)",
                "channel": "YouTube Professional Training",
                "url": f"https://www.youtube.com/results?search_query={quote_plus(f'{skill_name} {stage} tutorial')}",
            },
            {
                "title": f"{skill_name} Full Course & Practical Guide",
                "channel": "YouTube Deep Dive",
                "url": f"https://www.youtube.com/results?search_query={yt_deep_q}",
            },
        ]
        blogs_list = [
            {
                "title": f"{skill_name}: {stage}",
                "source": art_source,
                "url": art_url,
            },
            {
                "title": f"{skill_name} Reference & Standards",
                "source": sec_source,
                "url": sec_url,
            },
        ]
        milestones.append(
            {
                "day": idx,
                "task": f"[{stage}] {task_desc}",
                "completed": False,
                "resource_url": docs_url,
                "tutorial_url": f"https://www.youtube.com/results?search_query={yt_q}",
                "youtube_videos": yt_list,
                "blog_posts": blogs_list,
            }
        )

    return {
        "skill_name": skill_name,
        "category": category,
        "days_to_learn": 7,
        "milestones": milestones,
    }


_ROLE_AI_UPSKILLING_TRACKS: Dict[str, Dict[str, str]] = {
    "sales_bd": {
        "en": "AI for Sales: Cold-Email Personalization, CRM Workflows & Proposal Prep",
        "ka": "AI გაყიდვებში: ცივი მეილების პერსონალიზაცია, CRM ავტომატიზაცია და შეთავაზებები",
    },
    "finance_accounting": {
        "en": "AI for Finance & Excel: IFRS Reporting, Reconciliation & Forecasting Workflows",
        "ka": "AI ფინანსებსა და Excel-ში: IFRS ანგარიშგება და მონაცემთა ავტომატიზაცია",
    },
    "marketing_pr": {
        "en": "AI for Marketing: Content Strategy, Ad Copy Testing & Funnel Analytics",
        "ka": "AI მარკეტინგში: კონტენტის სტრატეგია, კამპანიების ტესტირება და ანალიტიკა",
    },
    "hr_recruiting": {
        "en": "AI for HR & Recruiting: Sourcing Prompts, Structured Interviews & People Ops",
        "ka": "AI HR-სა და რეკრუტინგში: კანდიდატების შერჩევა და სტრუქტურირებული ინტერვიუები",
    },
    "customer_service": {
        "en": "AI for Customer Support: Ticket Triage, Knowledge Base & Fast Escalation Macros",
        "ka": "AI მომხმარებელთა მხარდაჭერაში: სწრაფი პასუხების სისტემა და CRM პროცესები",
    },
    "healthcare_medical": {
        "en": "AI for Healthcare Admin: Clinical Documentation & Patient Communication Workflows",
        "ka": "AI ჯანდაცვის ადმინისტრირებაში: დოკუმენტაცია და პაციენტებთან კომუნიკაცია",
    },
    "hospitality_travel": {
        "en": "AI for Hospitality & Operations: Guest Communication, Pricing & Review Workflows",
        "ka": "AI სტუმარმასპინძლობაში: სტუმრებთან კომუნიკაცია და სერვისის ოპტიმიზაცია",
    },
    "logistics_supply_chain": {
        "en": "AI for Logistics & Procurement: Supplier Analysis, Routing & Inventory Planning",
        "ka": "AI ლოჯისტიკასა და შესყიდვებში: მომწოდებლების ანალიზი და მარაგების დაგეგმვა",
    },
    "legal_compliance": {
        "en": "AI for Legal & Compliance: Contract Review Checklists & Regulatory Summaries",
        "ka": "AI იურიდიულ და კომპლაენს საქმიანობაში: კონტრაქტების ანალიზი და რეგულაციები",
    },
}


class PlanService:
    """
    AI-driven skill gap analyzer & interactive roadmap generator powered by Gemini 2.5 Flash
    (+ optional Google Search grounding), generating live YouTube video tutorials and engineering blog posts.
    """

    def generate_plans_for_user(
        self,
        user: User,
        session: Session,
        force_refresh: bool = False,
        language: str = "en",
    ) -> List[SkillActionPlan]:
        lang = "ka" if str(language or getattr(user, "preferred_language", "en") or "en").lower().startswith("ka") else "en"
        gt = profile_repository.get_data(owner_email=user.email, user_id=user.id)
        existing_skills: set[str] = {str(s) for s in (gt.get("skills", {}).get("core") or [])}
        education_entries = list(gt.get("education") or [])
        is_guest = (user.email or "").strip().lower() == "guest@talentflow.local"
        candidate_prof = (
            profile_repository.get_profile_record(owner_email=user.email, user_id=user.id)
            if is_guest
            else session.exec(
                select(CandidateProfile)
                .where(CandidateProfile.user_id == user.id)
                .order_by(CandidateProfile.updated_at.desc())
            ).first()
        )
        gt_tax = gt.get("parsed_skills_taxonomy") if isinstance(gt.get("parsed_skills_taxonomy"), dict) else {}
        cand_gt = gt.get("candidate") if isinstance(gt.get("candidate"), dict) else {}
        primary_role = str(gt_tax.get("primary_role") or gt_tax.get("headline") or cand_gt.get("headline") or "Specialist")
        target_industry = str(gt_tax.get("target_industry") or "")
        if candidate_prof and isinstance(candidate_prof.parsed_skills, dict):
            primary_role = str(
                candidate_prof.parsed_skills.get("primary_role")
                or candidate_prof.parsed_skills.get("headline")
                or primary_role
            )
            target_industry = str(candidate_prof.parsed_skills.get("target_industry") or target_industry)
            for key in ("verified_skills", "all_skills", "qa_automation", "manual_qa", "languages", "api_and_performance", "cicd_and_devops", "core_skills"):
                for s in candidate_prof.parsed_skills.get(key) or []:
                    existing_skills.add(str(s))
        existing_lower = {s.lower() for s in existing_skills}

        existing_plans = session.exec(
            select(SkillActionPlan).where(SkillActionPlan.user_id == user.id)
        ).all()
        if existing_plans and not force_refresh:
            return existing_plans
        if force_refresh and existing_plans:
            for ep in existing_plans:
                if not ep.is_completed:
                    session.delete(ep)
            session.commit()

        # Compare CandidateProfile against missing requirements across live public or user-matched JobPosting rows
        gap_counts: Counter = Counter()
        market_jobs = session.exec(
            select(JobPosting)
            .where(
                (JobPosting.status != "FILTERED_OUT")
                & (JobPosting.user_id.is_(None) | (JobPosting.user_id == user.id))
            )
            .limit(35)
        ).all()
        for job in market_jobs:
            reqs = matcher_service.extract_job_requirements(job.title, job.description_raw)
            for req in reqs:
                if not skills_match_token(req, existing_lower):
                    gap_counts[req] += 1

        top_gaps = [skill for skill, _ in gap_counts.most_common(6)]
        role_low = primary_role.lower()
        is_qa_profile = any(k in role_low for k in ("qa", "test", "sdet", "quality"))
        has_ai_skill = any("ai " in ex or "ai-" in ex or "llm" in ex or "gemini" in ex or "copilot" in ex for ex in existing_lower)
        sector = _detect_plan_sector("", f"{primary_role} {target_industry}")
        if not has_ai_skill and not any("ai" in g.lower() or "llm" in g.lower() for g in top_gaps):
            if is_qa_profile:
                top_gaps.insert(0, "AI-Assisted QA & LLM Test Engineering" if lang == "en" else "AI-ით დამხმარე QA და ავტომატიზაცია")
            elif sector in _ROLE_AI_UPSKILLING_TRACKS:
                top_gaps.insert(0, _ROLE_AI_UPSKILLING_TRACKS[sector][lang])
            else:
                top_gaps.insert(
                    0,
                    f"Practical AI Workflows for {primary_role}" if lang == "en" else f"პრაქტიკული AI ინსტრუმენტები — {primary_role}",
                )
        if len(top_gaps) < 3:
            # Suggest domain-appropriate growth areas if fewer than 3 gaps exist yet in DB
            sector_defaults: Dict[str, List[str]] = {
                "logistics_supply_chain": ["SAP SCM", "Incoterms & Customs Compliance", "Supply Chain Analytics"],
                "finance_accounting": ["IFRS Financial Reporting", "Georgian Tax Code (RS.ge)", "Financial Modeling"],
                "banking_insurance": ["Credit Risk Assessment", "KYC / AML Compliance", "NBG Regulatory Reporting"],
                "legal_compliance": ["Contract Drafting & Redlining", "Georgian Administrative & Civil Law", "Regulatory Compliance"],
                "public_sector": ["Public Policy Analysis", "Administrative Law (matsne.gov.ge)", "Stakeholder Reporting"],
                "healthcare_medical": ["Evidence-Based Clinical Protocols", "Patient Safety & Quality Audit", "Medical Documentation"],
                "pharmacy_biotech": ["GMP / GDP Regulatory Standards", "Pharmacovigilance", "Clinical Pharmacology"],
                "hospitality_travel": ["Revenue Management & PMS", "Guest Experience SOPs", "Service Recovery"],
                "aviation_tourism": ["IATA Operations & Ticketing", "Tour Operations Management", "Customer Escalation Handling"],
                "marketing_pr": ["Performance Marketing & GA4", "Content & Brand Strategy", "Campaign Funnel Analytics"],
                "media_design": ["Design Systems & Figma", "Editorial & Visual Storytelling", "UX Research"],
                "engineering_construction": ["AutoCAD & BIM Fundamentals", "Project Cost Estimation", "Construction Safety Standards"],
                "agriculture_food": ["HACCP Food Safety Compliance", "Quality Assurance in Agro-Production", "Sustainable Yield Planning"],
                "education_teaching": ["Modern Curriculum Design", "Formative Assessment Rubrics", "Interactive Classroom Methods"],
                "sales_bd": ["Consultative B2B Discovery", "CRM Pipeline Management", "Commercial Negotiation"],
                "customer_service": ["Multi-Channel SLA & Escalation", "CRM & Zendesk Workflows", "Conflict Resolution"],
                "hr_recruiting": ["Structured Competency Interviewing", "Georgian Labor Law Compliance", "People Analytics"],
            }
            fallback_extras = (
                ["AI-Assisted QA & LLM Test Engineering", "Docker", "k6 Performance Testing"]
                if is_qa_profile
                else ["Data Literacy & Analytical Reporting", "Structured Problem Solving", "Professional Documentation"]
            )
            extras = sector_defaults.get(sector, fallback_extras)
            for ex_gap in extras:
                if all(ex_gap.lower() != g.lower() for g in top_gaps):
                    top_gaps.append(ex_gap)

        edu_summary = "; ".join(
            f"{e.get('degree', '')} — {e.get('institution', '')} ({e.get('faculty', '')})".strip(" —()")
            for e in education_entries[:3]
            if isinstance(e, dict)
        ) or "Not specified"
        certs = [str(c).strip() for c in (gt.get("certifications") or []) if str(c).strip()][:5]
        if certs:
            edu_summary = f"{edu_summary} | Certifications: {', '.join(certs)}"

        prefs = gt.get("preferences") if isinstance(gt.get("preferences"), dict) else {}
        sen_lbl = str(prefs.get("seniority_level") or gt_tax.get("seniority_level") or "").strip()
        exp_yrs = prefs.get("years_of_experience")
        if exp_yrs is None and candidate_prof is not None:
            exp_yrs = candidate_prof.experience_years
        seniority_summary = " / ".join(
            p for p in (sen_lbl or "Specialist", f"{exp_yrs:g} yrs experience" if exp_yrs is not None else "") if p
        )
        t_markets = [str(m) for m in (prefs.get("target_markets") or []) if str(m).strip()]
        t_emp = [str(e) for e in (prefs.get("employment_types") or []) if str(e).strip()]
        markets_summary = ", ".join(t_markets + t_emp) or "Georgia Local + EU/US Remote B2B"

        wh_lines: List[str] = []
        for w in list(gt.get("work_history") or [])[:4]:
            if isinstance(w, dict):
                bullets_s = " | ".join(str(b).strip()[:140] for b in (w.get("highlights") or [])[:2] if str(b).strip())
                wh_lines.append(
                    f"- {w.get('role', '')} @ {w.get('company', '')} ({w.get('start_date', '')}–{w.get('end_date', '')}): {bullets_s}"
                )
        for p in list(gt.get("projects") or [])[:3]:
            if isinstance(p, dict):
                wh_lines.append(f"- Project: {p.get('title') or p.get('name', '')} — {str(p.get('description') or '')[:140]}")
        work_and_projects_summary = "\n".join(wh_lines) or "No commercial work history recorded yet."
        raw_cv_excerpt = (
            str(candidate_prof.raw_markdown or "").strip()[:2200]
            if candidate_prof is not None and candidate_prof.raw_markdown
            else str(cand_gt.get("summary") or "").strip()[:1200]
        ) or "Use structured fields above."

        soft_skills = [str(s) for s in ((gt.get("skills") or {}).get("soft") or []) if str(s).strip()]
        combined_existing = list(dict.fromkeys(list(existing_skills) + soft_skills))

        plans_data: List[Dict[str, Any]] = []
        generation_mode = "deterministic_fallback"
        if gemini_service.is_available:
            try:
                plans_data = self._generate_with_gemini(
                    existing_skills=combined_existing,
                    top_gaps=top_gaps[:8],
                    primary_role=primary_role,
                    target_industry=target_industry or sector,
                    education_summary=edu_summary,
                    seniority_summary=seniority_summary,
                    markets_summary=markets_summary,
                    work_and_projects_summary=work_and_projects_summary,
                    cv_excerpt=raw_cv_excerpt,
                    language=lang,
                    user_id=user.id,
                )
                generation_mode = "llm"
            except Exception as e:
                logger.warning(f"Gemini skill roadmap generation fallback: {e}")

        if not plans_data:
            plans_data = [_build_dynamic_skill_roadmap(skill, role=primary_role) for skill in top_gaps[:3]]

        created_plans: List[SkillActionPlan] = []
        for pd in plans_data[:3]:
            milestones = pd.get("milestones", [])
            skill_lbl = str(pd.get("skill_name") or top_gaps[0])
            why_demanded = str(pd.get("why_demanded") or "").strip()
            for idx_m, m in enumerate(milestones):
                if isinstance(m, dict):
                    m["generation_mode"] = generation_mode
                    m["language"] = lang
                    if idx_m == 0 and why_demanded:
                        m["why_demanded"] = why_demanded
                    m.setdefault("resource_url", _default_docs_url(skill_lbl, role=primary_role))
                    if not m.get("youtube_videos"):
                        m["youtube_videos"] = [
                            {
                                "title": f"{skill_lbl} Tutorial ({m.get('day', 1)})",
                                "channel": "YouTube Search",
                                "url": f"https://www.youtube.com/results?search_query={quote_plus(skill_lbl + ' tutorial')}",
                            }
                        ]
                    if not m.get("blog_posts"):
                        sec_det = _detect_plan_sector(skill_lbl, primary_role)
                        sec_cfg = _NON_TECH_SECTOR_RESOURCES.get(sec_det)
                        m["blog_posts"] = [
                            {
                                "title": f"{skill_lbl} Practical Guide",
                                "source": str(sec_cfg["article_source"]) if sec_cfg else "Coursera Guides",
                                "url": (
                                    str(sec_cfg["article_url_tpl"]).replace("{q}", quote_plus(skill_lbl))
                                    if sec_cfg
                                    else f"https://www.coursera.org/search?query={quote_plus(skill_lbl)}"
                                ),
                            }
                        ]
                    m.setdefault("tutorial_url", m["youtube_videos"][0]["url"])

            plan = SkillActionPlan(
                user_id=user.id,
                skill_name=skill_lbl,
                category=str(pd.get("category", "AI_UPSKILLING" if "ai" in skill_lbl.lower() else "CORE_GAP")),
                days_to_learn=int(pd.get("days_to_learn", len(milestones) or 7)),
                milestones=milestones,
                is_completed=False,
            )
            session.add(plan)
            created_plans.append(plan)

        session.commit()
        for p in created_plans:
            session.refresh(p)
        return created_plans

    def _generate_with_gemini(
        self,
        existing_skills: List[str],
        top_gaps: List[str],
        primary_role: str = "Specialist",
        target_industry: str = "general_professional",
        education_summary: str = "Not specified",
        seniority_summary: str = "Specialist",
        markets_summary: str = "Georgia Local + EU/US Remote B2B",
        work_and_projects_summary: str = "Not specified",
        cv_excerpt: str = "Not specified",
        language: str = "en",
        user_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        from ..prompts import render_prompt_template

        lang = "ka" if str(language or "en").lower().startswith("ka") else "en"
        lang_name = "Georgian (ქართული)" if lang == "ka" else "English"
        lang_dir = (
            "Write ALL task descriptions, rationales, and titles in natural professional Georgian (ქართული)."
            if lang == "ka"
            else "Write ALL task descriptions, rationales, and titles in concise, actionable English."
        )
        prompt, _ver = render_prompt_template(
            "action_plan",
            language_directive=lang_dir,
            language_name=lang_name,
            primary_role=primary_role,
            target_industry=target_industry,
            seniority_summary=seniority_summary,
            markets_summary=markets_summary,
            education_summary=education_summary,
            work_and_projects_summary=work_and_projects_summary,
            cv_excerpt=cv_excerpt,
            existing_skills_json=json.dumps(existing_skills[:35], ensure_ascii=False),
            top_gaps_json=json.dumps(top_gaps, ensure_ascii=False),
        )
        parsed = gemini_service.generate_json(
            prompt,
            task_type="action_plan",
            model_tier="quality",
            temperature=0.25,
            user_id=user_id,
            ttl_seconds=86400,
        )
        if isinstance(parsed, list) and parsed:
            return parsed
        if isinstance(parsed, dict) and isinstance(parsed.get("items"), list) and parsed["items"]:
            return parsed["items"]
        raise ValueError("Invalid Gemini action plan JSON shape")

    def toggle_milestone(self, plan: SkillActionPlan, milestone_index: int, session: Session) -> SkillActionPlan:
        milestones = copy.deepcopy(list(plan.milestones))
        if 0 <= milestone_index < len(milestones):
            current_status = milestones[milestone_index].get("completed", False)
            milestones[milestone_index]["completed"] = not current_status

        plan.milestones = milestones
        all_done = all(m.get("completed", False) for m in milestones)
        plan.is_completed = all_done
        flag_modified(plan, "milestones")
        session.add(plan)
        session.commit()
        session.refresh(plan)

        if all_done:
            self._ingest_mastered_skill(plan.skill_name, session, user_id=plan.user_id)

        return plan

    def complete_and_verify_plan(self, plan: SkillActionPlan, session: Session) -> SkillActionPlan:
        """Marks every milestone completed, completes the plan, and promotes the skill to Verified Skills."""
        milestones = copy.deepcopy(list(plan.milestones or []))
        for m in milestones:
            if isinstance(m, dict):
                m["completed"] = True
        plan.milestones = milestones
        plan.is_completed = True
        flag_modified(plan, "milestones")
        session.add(plan)
        session.commit()
        session.refresh(plan)
        self._ingest_mastered_skill(
            plan.skill_name,
            session,
            user_id=plan.user_id,
            evidence=f"Completed {len(milestones) or plan.days_to_learn}-day Action Plan ({plan.category})",
        )
        return plan

    def _ingest_mastered_skill(
        self,
        skill_name: str,
        session: Session,
        user_id: Optional[int] = None,
        evidence: Optional[str] = None,
    ) -> None:
        try:
            stmt = select(CandidateProfile)
            if user_id is not None:
                stmt = stmt.where(CandidateProfile.user_id == user_id)
            candidate_prof = session.exec(
                stmt.order_by(CandidateProfile.updated_at.desc())
            ).first()
            if candidate_prof:
                parsed = dict(candidate_prof.parsed_skills or {})
                all_sk = list(parsed.get("all_skills", []))
                if skill_name not in all_sk:
                    all_sk.append(skill_name)
                    parsed["all_skills"] = all_sk
                    candidate_prof.parsed_skills = parsed
                    session.add(candidate_prof)
                    logger.info("Ingested mastered skill '%s' into CandidateProfile", skill_name)

            owner_user = session.get(User, user_id) if user_id is not None else None
            owner_email = owner_user.email if owner_user else None
            gt = profile_repository.get_data(owner_email=owner_email, user_id=user_id)
            skills_dict = gt.setdefault("skills", {})
            gt_core = skills_dict.setdefault("core", [])
            updated = False
            if not any(str(s).strip().lower() == skill_name.strip().lower() for s in gt_core):
                gt_core.append(skill_name)
                updated = True
            verifs = list(skills_dict.get("verifications") or [])
            if not any(isinstance(v, dict) and str(v.get("name") or "").strip().lower() == skill_name.strip().lower() for v in verifs):
                verifs.append({
                    "name": skill_name,
                    "tier": "verified_certified",
                    "proficiency": "proficient",
                    "evidence": evidence or "Completed Skill Gap Action Plan",
                })
                skills_dict["verifications"] = verifs
                updated = True
            if updated:
                profile_repository.update_data(gt, owner_email=owner_email, user_id=user_id)
        except Exception as e:
            logger.warning(f"Error updating candidate profile with completed skill: {e}")


plan_service = PlanService()
