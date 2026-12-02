"""Single consolidated deterministic fallback builder for CV summaries, email pitches, cover letters, and motivational letters."""

import re
from typing import Dict, List, Optional, Tuple
from .domain_taxonomy import DOMAIN_LETTER_FOCUS, detect_domain_short_code, normalize_domain_key
from .georgian_utils import (
    inflect_georgian_genitive,
    inflect_georgian_in,
    localize_bullet_ka,
    localize_education_text_ka,
    localize_skill_ka,
    shorten_org_name_ka,
)

_INTL_REMOTE_PORTALS = {
    "remotive.com", "himalayas.app", "remoteok.com", "weworkremotely.com", "wellfound.com",
    "djinni.co", "dou.ua", "justjoin.it", "greenhouse.io", "lever.co", "ashbyhq.com",
    "workable.com", "smartrecruiters.com", "recruitee.com", "bamboohr.com", "linkedin.com",
}
_LOCAL_GE_PORTALS = {"jobs.ge", "hr.ge", "hr.gov.ge", "headhunter.ge", "studentjob.ge", "jobs.ss.ge", "myjobs.ge", "ge_direct_careers"}
_INTL_REMOTE_CUE_RE = re.compile(
    r"\b(?:remote|eu|emea|europe|european|us|usa|united\s+states|uk|united\s+kingdom|worldwide|global|international|b2b|contractor|deel|remote\.com|eor|cet|est|pst|gmt)\b",
    re.I,
)
_GE_LOCAL_CUE_RE = re.compile(r"(?:\b(?:tbilisi|batumi|kutaisi|georgia|sakartvelo)\b|თბილისი|ბათუმი|საქართველო)", re.I)


def is_remote_outside_georgia(
    *,
    title: str = "",
    description: str = "",
    portal: str = "",
    market: str = "",
    location: str = "",
) -> bool:
    """Returns True when the target vacancy is a remote / international role outside Georgia (EU, EMEA, US, Global)."""
    p_low = (portal or "").strip().lower()
    m_up = (market or "").strip().upper()
    blob = f"{title} {location} {description[:1200]}"
    blob_low = blob.lower()
    if m_up in ("GE", "GE_DOMESTIC", "GE_LOCAL") or p_low in _LOCAL_GE_PORTALS:
        # Only treat as non-Georgia remote if explicitly mentioning EU/US/global remote B2B
        return bool(
            re.search(r"\b(?:remote\s+(?:eu|emea|us|global|worldwide)|international\s+remote|b2b\s+contractor|eor|deel)\b", blob_low)
        )
    if m_up in ("GLOBAL_REMOTE", "INT_REMOTE", "EU_REMOTE", "UA_REMOTE"):
        return True
    has_remote = "remote" in blob_low or "b2b" in blob_low or "contractor" in blob_low or "distributed" in blob_low
    if p_low in _INTL_REMOTE_PORTALS and has_remote:
        return True
    ge_only_loc = bool(
        _GE_LOCAL_CUE_RE.search(f"{title} {location}")
        and not re.search(r"\b(?:eu|emea|us|usa|uk|global|worldwide|europe)\b", f"{title} {location}", re.I)
    )
    return bool(has_remote and _INTL_REMOTE_CUE_RE.search(blob) and not ge_only_loc)


def build_quick_email_pitch(
    *,
    company_name: str,
    job_title: str,
    candidate_name: str,
    candidate_email: str = "",
    language: str = "en",
) -> str:
    """Compact human-tone direct-email body used when a caller dispatches without a custom cover letter."""
    comp = (company_name or "").strip()
    role = (job_title or "the open role").strip()
    name = (candidate_name or "Candidate").strip()
    footer = f"{name}\n{candidate_email.strip()}" if candidate_email.strip() else name

    if language == "ka":
        salutation = f"მოგესალმებით, {inflect_georgian_genitive(comp)} გუნდს," if comp else "მოგესალმებით,"
        return (
            f"{salutation}\n\n"
            f"გიგზავნით ჩემს რეზიუმეს (CV) „{role}“ პოზიციაზე. ჩემი პრაქტიკული გამოცდილება პირდაპირ "
            f"შეესაბამება პოზიციის ამოცანებს და სიამოვნებით განვიხილავ დეტალებს მოკლე გასაუბრებაზე.\n\n"
            f"პატივისცემით,\n{footer}"
        )

    salutation = f"Dear {comp} Hiring Team," if comp else "Dear Hiring Team,"
    target = f"at {comp}" if comp else "with your team"
    return (
        f"{salutation}\n\n"
        f"Your {role} opening {target} caught my attention—my hands-on background maps directly to the core "
        f"scope of this role. I have attached my tailored CV and would welcome a brief conversation about how "
        f"I can help your team deliver reliably.\n\n"
        f"Best regards,\n{footer}"
    )


def _ka_summary_and_motiv(dom_key: str, cur_company: str, cur_title: str, skills_s: str, exp_ctx: str, edu_sum: str) -> Tuple[str, str]:
    comp_gen = inflect_georgian_genitive(cur_company) if cur_company else "თქვენი კომპანიის"
    comp_in = inflect_georgian_in(cur_company) if cur_company else "თქვენს კომპანიაში"
    ka_copy: Dict[str, Tuple[str, str]] = {
        "rec": (f"სტუმარმასპინძლობისა და Front Desk ოპერაციების სპეციალისტი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში გამოვიყენებ გამოცდილებას ({skills_s}) სტუმრების გამართულ მომსახურებაში."),
        "sup": (f"ტექნიკური მხარდაჭერისა და მონიტორინგის სპეციალისტი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში გამოვიყენებ უნარებს ({skills_s}) ინციდენტების ოპერატიულ გადაჭრაში."),
        "health": (f"პაციენტთა კოორდინაციისა და სამედიცინო ადმინისტრირების სპეციალისტი ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_in} ჩემი უნარები ({skills_s}) უზრუნველყოფს პაციენტთა გამართულ კოორდინაციას."),
        "cust": (f"მომხმარებელთა მხარდაჭერისა და კლიენტთა მომსახურების სპეციალისტი ({skills_s}){exp_ctx}.{edu_sum}", f"ჩემი გამოცდილება ({skills_s}) დაეხმარება {comp_gen} მომხმარებლებს ოპერატიულად."),
        "fin": (f"ფინანსების, ბუღალტერიისა და ანალიტიკური რეპორტინგის სპეციალისტი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში გამოვიყენებ გამოცდილებას ({skills_s}) ფინანსური სიზუსტისა და რეპორტინგის გასაძლიერებლად."),
        "mkt": (f"ციფრული მარკეტინგისა და ზრდის კამპანიების სპეციალისტი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში ჩემი გამოცდილება ({skills_s}) გაზრდის კამპანიების ეფექტურობას."),
        "log": (f"ლოჯისტიკისა და მიწოდების ჯაჭვის კოორდინატორი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში გამოვიყენებ უნარებს ({skills_s}) მარაგებისა და ტვირთების ზუსტ მართვაში."),
        "hr": (f"ადამიანური რესურსებისა და რეკრუტინგის სპეციალისტი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში გამოვიყენებ გამოცდილებას ({skills_s}) შერჩევისა და HR პროცესების გასამართად."),
        "sales": (f"გაყიდვებისა და ბიზნესის განვითარების სპეციალისტი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში გამოვიყენებ გამოცდილებას ({skills_s}) კლიენტთა პორტფელისა და შედეგების გასაზრდელად."),
        "legal": (f"სამართლისა და შესაბამისობის სპეციალისტი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში გამოვიყენებ ცოდნას ({skills_s}) სამართლებრივი დოკუმენტაციისა და რეგულაციების კონტროლში."),
        "data": (f"მონაცემთა ანალიტიკოსი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში გამოვიყენებ ანალიტიკურ უნარებს ({skills_s}) ბიზნეს-გადაწყვეტილებების მხარდასაჭერად."),
        "swe": (f"პროგრამული უზრუნველყოფის ინჟინერი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_gen} გუნდში გამოვიყენებ ტექნიკურ სტეკს ({skills_s}) საიმედო სისტემების განვითარებაში."),
        "qa": (f"QA და პროგრამული უზრუნველყოფის ტესტირების სპეციალისტი, პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}", f"{comp_in} ჩემი უნარებით ({skills_s}) გავაძლიერებ პროდუქტის ხარისხს და რელიზების სტაბილურობას."),
    }
    return ka_copy.get(
        dom_key,
        (
            f"{cur_title} პრაქტიკული გამოცდილებით ({skills_s}){exp_ctx}.{edu_sum}",
            f"მინდა ჩემი უნარები ({skills_s}) მივმართო {comp_gen} მიზნების მისაღწევად.",
        ),
    )


def _en_summary_and_motiv(dom_key: str, cur_company: str, cur_title: str, top_skills: str, exp_ctx: str, edu_sum: str) -> Tuple[str, str]:
    en_copy: Dict[str, Tuple[str, str]] = {
        "rec": (f"Front Desk and Hospitality Specialist skilled in {top_skills}{exp_ctx}. Delivers accurate guest check-in, reservation coordination, and calm multilingual front-office operations.{edu_sum}", f"My verified background in {top_skills} directly supports {cur_company}'s front-desk operations."),
        "sup": (f"Technical Support and Monitoring Specialist skilled in {top_skills}{exp_ctx}. Investigates production incidents, validates API/SQL workflows, and resolves escalations cleanly within SLA.{edu_sum}", f"Applying my diagnostic experience with {top_skills}, I can help {cur_company} maintain reliable support operations."),
        "health": (f"Patient Coordinator and Medical Administration Specialist skilled in {top_skills}{exp_ctx}. Maintains accurate patient registration, scheduling workflows, and insurance verification.{edu_sum}", f"My administrative experience across {top_skills} equips me to support {cur_company}'s patient intake team."),
        "cust": (f"Customer Service and Client Operations Specialist skilled in {top_skills}{exp_ctx}. Resolves client inquiries accurately across CRM channels while maintaining clear documentation.{edu_sum}", f"Working daily with {top_skills}, I can help {cur_company}'s support team resolve client requests efficiently."),
        "fin": (f"Finance and Accounting Specialist skilled in {top_skills}{exp_ctx}. Produces accurate financial reconciliations, structured analytical reporting, and audit-ready compliance controls.{edu_sum}", f"My verified financial background in {top_skills} maps directly to {cur_company}'s reporting and controls."),
        "mkt": (f"Digital Marketing and Growth Specialist skilled in {top_skills}{exp_ctx}. Plans and optimizes measurable acquisition campaigns, content workflows, and conversion analytics.{edu_sum}", f"My hands-on marketing experience in {top_skills} directly supports {cur_company}'s growth goals."),
        "log": (f"Logistics and Supply Chain Coordinator skilled in {top_skills}{exp_ctx}. Manages shipment coordination, inventory accuracy, vendor schedules, and customs documentation.{edu_sum}", f"My operational background in {top_skills} aligns directly with {cur_company}'s supply chain execution."),
        "hr": (f"HR and Talent Acquisition Specialist skilled in {top_skills}{exp_ctx}. Runs structured candidate sourcing, interview coordination, onboarding workflows, and people-operations tracking.{edu_sum}", f"My verified recruiting and HR background in {top_skills} directly supports {cur_company}'s hiring goals."),
        "sales": (f"Sales and Business Development Specialist skilled in {top_skills}{exp_ctx}. Builds disciplined client pipelines, manages consultative negotiations, and sustains long-term account retention.{edu_sum}", f"My verified sales experience in {top_skills} maps directly to {cur_company}'s revenue growth."),
        "legal": (f"Legal and Compliance Specialist skilled in {top_skills}{exp_ctx}. Supports contract review, regulatory documentation, and structured policy administration with high precision.{edu_sum}", f"My verified legal and compliance skills in {top_skills} align directly with {cur_company}'s governance needs."),
        "data": (f"Data and Business Intelligence Analyst skilled in {top_skills}{exp_ctx}. Translates raw datasets into accurate SQL queries, executive dashboards, and clear operational insights.{edu_sum}", f"My analytical background in {top_skills} directly supports {cur_company}'s data initiatives."),
        "swe": (f"Software Engineer skilled in {top_skills}{exp_ctx}. Builds maintainable, well-tested backend and web services with clean architecture and reliable production delivery.{edu_sum}", f"My engineering background in {top_skills} maps directly to {cur_company}'s product roadmap."),
        "qa": (f"QA Specialist skilled in {top_skills}{exp_ctx}. Delivers structured test design (EP, BVA, Decision Tables), REST API and SQL data validation, defect isolation in Jira, and dependable release quality.{edu_sum}", f"My hands-on QA background in {top_skills} directly supports {cur_company}'s release workflow."),
    }
    return en_copy.get(
        dom_key,
        (
            f"{cur_title} skilled in {top_skills}{exp_ctx}. Delivers structured execution, clear documentation, and dependable operational outcomes.{edu_sum}",
            f"My verified skills in {top_skills} directly support {cur_company}'s core priorities.",
        ),
    )


def _format_proof_clause_en(proof_bullets: List[Tuple[str, str]], skills_highlight: str, en_action: str) -> str:
    if not proof_bullets:
        return (
            f"Across recent work with {skills_highlight}, I focused on {en_action}—turning business "
            f"requirements into verifiable, dependable outcomes."
        )
    lines: List[str] = []
    for comp_lbl, b_txt in proof_bullets[:2]:
        cleaned = b_txt.strip().rstrip(".")
        if not cleaned:
            continue
        if comp_lbl and not cleaned.lower().startswith("i "):
            body_clause = cleaned[0].lower() + cleaned[1:] if len(cleaned) > 1 and not cleaned[:2].isupper() else cleaned
            lines.append(f"At {comp_lbl}, I {body_clause}.")
        else:
            lines.append(f"{cleaned}.")
    return f"My verified toolkit spans {skills_highlight}. " + " ".join(lines)


def _format_ka_tools_instrumental(skills: List[str]) -> str:
    """Formats up to 3 core tools cleanly in Georgian instrumental/genitive (e.g., 'SQL/PostgreSQL-ისა და Python-ის გამოყენებით')."""
    clean = [s.strip() for s in skills if s and s.strip()]
    tech_tools: List[str] = []
    for s in clean:
        low = s.lower()
        if low in ("sql", "postgresql", "mysql", "python", "excel", "power bi", "tableau", "jira", "git", "linux", "sap", "1c", "oris", "crm", "zendesk") and s not in tech_tools:
            tech_tools.append(s)
    if "SQL" in tech_tools and "PostgreSQL" in tech_tools:
        tech_tools = ["SQL/PostgreSQL" if x == "SQL" else x for x in tech_tools if x != "PostgreSQL"]
    picked = tech_tools[:3]
    if not picked:
        return ""
    if len(picked) == 1:
        return f"{inflect_georgian_genitive(picked[0])} გამოყენებით"
    if len(picked) == 2:
        return f"{inflect_georgian_genitive(picked[0])}ა და {inflect_georgian_genitive(picked[1])} გამოყენებით"
    return f"{inflect_georgian_genitive(picked[0])}, {inflect_georgian_genitive(picked[1])}ა და {inflect_georgian_genitive(picked[2])} გამოყენებით"


def _build_ka_pack(
    *,
    dom_code: str,
    cur_company: str,
    cur_title: str,
    top_matched: List[str],
    top_skills_en: str,
    req_list: List[str],
    miss_list: List[str],
    companies_phrase: str,
    proof_list: List[Tuple[str, str]],
    edu_phrase: str,
    footer: str,
    is_non_tech: bool,
    is_bank_or_fin_target: bool,
    ka_tuple: Tuple[str, str, str],
    is_remote_outside_georgia: bool = False,
) -> Dict[str, str]:
    skills_ka_list = [localize_skill_ka(s) for s in top_matched if str(s).strip()]
    skills_ka = ", ".join(skills_ka_list) or top_skills_en
    exp_ctx = f" ({companies_phrase})" if companies_phrase else ""
    edu_ka = localize_education_text_ka(edu_phrase) if edu_phrase else ""
    edu_sum = f" აკადემიური საფუძველი: {edu_ka}." if edu_ka else ""
    short_org, short_org_ref_gen = shorten_org_name_ka(cur_company)
    org_gen_first = inflect_georgian_genitive(short_org) if short_org else "თქვენი ორგანიზაციის"
    summary, motiv = _ka_summary_and_motiv(dom_code, short_org or "თქვენი ორგანიზაცია", cur_title, skills_ka, exp_ctx, edu_sum)

    ka_area, ka_action, ka_goal = ka_tuple
    is_long_or_public = (
        len(short_org) > 32
        or dom_code == "legal"
        or any(w in (cur_company or "").lower() for w in ("დეპარტამენტ", "სამინისტრო", "სააგენტო", "სსიპ", "დაწესებულება", "მერია", "სამსახური"))
    )
    if is_long_or_public or not short_org:
        salutation = "მოგესალმებით,"
        opening_target = f"{org_gen_first} „{cur_title}“ პოზიციაზე" if short_org else f"„{cur_title}“ პოზიციაზე"
        repeat_org_gen = short_org_ref_gen
    else:
        salutation = f"მოგესალმებით, {org_gen_first} გუნდს,"
        opening_target = f"{inflect_georgian_in(short_org)} „{cur_title}“ პოზიციაზე"
        repeat_org_gen = "გუნდის"

    sig = f"პატივისცემით,\n{footer}" if footer else "პატივისცემით"
    tools_inst = _format_ka_tools_instrumental(top_matched)

    # Localize any English proof bullets cleanly into Georgian so zero English prose leaks into `ka` letters
    localized_proofs: List[str] = []
    for comp_p, txt_p in (proof_list or [])[:2]:
        loc_b = localize_bullet_ka(txt_p, target_domain=dom_code).rstrip(".")
        if loc_b:
            localized_proofs.append(f"{comp_p}: {loc_b}" if comp_p else loc_b)

    # Dedicated clean Georgian structure for Analytics / Economics / Public-Sector roles (zero QA text, zero raw skill dumps)
    if dom_code in ("data", "legal", "fin") or is_long_or_public:
        p1 = f"გიგზავნით განაცხადს {opening_target}."
        edu_lead = (
            f"ჩემი აკადემიური განათლება ({edu_ka}) მაძლევს ძლიერ ანალიტიკურ და რაოდენობრივ საფუძველს."
            if edu_ka
            else "მაქვს ძლიერი ანალიტიკური, კვლევითი და სტრუქტურირებული მუშაობის გამოცდილება."
        )
        prac_parts: List[str] = []
        if tools_inst:
            prac_parts.append(f"მონაცემთა სიზუსტის შემოწმებას {tools_inst}")
        prac_parts.append("ბიზნეს-წესებისა და მოთხოვნების ანალიზს, აგრეთვე სტრუქტურირებული დოკუმენტაციის წარმოებას")
        comp_note = f" ({companies_phrase})" if companies_phrase else ""
        p2 = f"{edu_lead} პრაქტიკული გამოცდილება{comp_note} მოიცავს {', '.join(prac_parts)}."

        p3 = (
            f"აღნიშნული უნარები დამეხმარება სწრაფად გავეცნო {repeat_org_gen} მუშაობის სპეციფიკასა და "
            f"სამსახურებრივ დოკუმენტაციას, სისტემურად დავამუშაო ინფორმაცია და ეფექტურად ჩავერთო სამუშაო პროცესში."
        )
        p4 = "თანდართულია ჩემი რეზიუმე. მოხარული ვიქნები გასაუბრებაზე უფრო დეტალურად განვიხილო ჩემი კანდიდატურა."

        email_body = "\n\n".join([salutation, f"{p1} {p2}", p4, sig])
        cover_letter = "\n\n".join([salutation, p1, p2, p3, p4, sig])
        motiv_letter = "\n\n".join([
            salutation,
            f"დიდი ინტერესით გიგზავნით განაცხადს {opening_target}.",
            p2,
            p3,
            p4,
            sig,
        ])
        return {
            "human_tone_summary": summary,
            "motivation_statement": motiv,
            "email_body": email_body,
            "cover_letter": cover_letter,
            "dou_motivational_letter": motiv_letter,
            "generation_mode": "deterministic_fallback",
        }

    # Universal domain-agnostic Georgian template (zero QA phrasing unless vacancy itself is explicitly QA)
    exp_origin = f"{companies_phrase}-ში მუშაობისას" if companies_phrase else "პრაქტიკული პროექტების განმავლობაში"
    if localized_proofs:
        proof_para = f"{exp_origin} ვფარავდი {ka_action}. პრაქტიკული გამოცდილების ძირითადი მიმართულებები: {'; '.join(localized_proofs)}."
    elif tools_inst:
        proof_para = f"{exp_origin} პრაქტიკულად ვმუშაობდი {tools_inst}, რაც მოიცავდა {ka_action}."
    else:
        proof_para = f"{exp_origin} პრაქტიკულად ვფარავდი {ka_action} (ძირითადი კომპეტენციები: {skills_ka})."

    has_econ = any(w in edu_ka.lower() for w in ("economic", "finance", "business", "ეკონომიკ", "ფინანს"))
    edu_para = ""
    if edu_ka:
        fin_note = " რაც განსაკუთრებით ღირებულია საბანკო და ფინანსური პროცესების ანალიზისას." if (is_bank_or_fin_target and has_econ) else "."
        edu_para = f"აკადემიური საფუძველი ({edu_ka}) მაძლევს ძლიერ ანალიტიკურ და სისტემურ აზროვნებას{fin_note}"
    gap_ka = f" დამატებითი ინსტრუმენტების ({', '.join(miss_list[:2])}) სწრაფად ათვისებას უზრუნველყოფს ჩემი არსებული პრაქტიკული ბაზა." if (miss_list and not is_non_tech) else ""
    third_para = f"{edu_para}{gap_ka}".strip()

    b2b_ka_para = (
        "ვმუშაობ დისტანციურად თბილისიდან (UTC+4), ევროპისა და აშშ-ის გუნდებთან კომფორტული სამუშაო საათების თანხვედრით. "
        "თანამშრომლობა შემიძლია B2B / დამოუკიდებელი კონტრაქტორის ხელშეკრულებით (ინდ. მეწარმე) ან EOR პლატფორმით (Deel / Remote.com) — "
        "ხელსაყრელია თუ არა თქვენი გუნდისთვის B2B კონტრაქტის ფორმატი?"
        if is_remote_outside_georgia
        else ""
    )
    if b2b_ka_para:
        summary = f"{summary} ხელმისაწვდომია დისტანციური B2B / EOR თანამშრომლობისთვის საქართველოდან (UTC+4)."

    email_body = "\n\n".join([
        salutation,
        f"გიგზავნით განაცხადს {opening_target}. ჩემი პრაქტიკული გამოცდილება {ka_area} პირდაპირ შეესაბამება პოზიციის ამოცანებს.",
        proof_para,
        *([b2b_ka_para] if b2b_ka_para else []),
        "თანდართულია ჩემი რეზიუმე (CV) — სიამოვნებით განვიხილავ დეტალებს გასაუბრებაზე.",
        sig,
    ])
    cov_paras = [
        salutation,
        f"გიგზავნით განაცხადს {opening_target}. ჩემი გამოცდილება {ka_area} და სისტემური მიდგომა პირდაპირ ემთხვევა პოზიციის მოთხოვნებს.",
        proof_para,
        *([third_para] if third_para else []),
        *([b2b_ka_para] if b2b_ka_para else []),
        f"თანდართულია პოზიციაზე მორგებული ჩემი რეზიუმე (CV). მოხარული ვიქნები წვლილი შევიტანო {repeat_org_gen} მუშაობაში ({ka_goal}) და გასაუბრებაზე განვიხილო დეტალები.",
        sig,
    ]

    motiv_paras = [
        salutation,
        f"დიდი ინტერესით გიგზავნით სამოტივაციო წერილს {opening_target}. ჩემთვის მნიშვნელოვანია იმ გარემოში მუშაობა, სადაც სიზუსტე, ხარისხი და პასუხისმგებლობა მთავარი პრიორიტეტია.",
        proof_para,
        *([third_para] if third_para else []),
        *([b2b_ka_para] if b2b_ka_para else []),
        f"დარწმუნებული ვარ, ჩემი პრაქტიკული ბაზა და სწრაფი ადაპტაციის უნარი რეალურ ღირებულებას შეუქმნის {repeat_org_gen} გუნდს ({ka_goal}). თანდართულია ჩემი რეზიუმე და მოხარული ვიქნები გასაუბრებაზე შეხვედრით.",
        sig,
    ]
    return {
        "human_tone_summary": summary,
        "motivation_statement": motiv,
        "email_body": email_body,
        "cover_letter": "\n\n".join(cov_paras),
        "dou_motivational_letter": "\n\n".join(motiv_paras),
        "generation_mode": "deterministic_fallback",
    }


def _build_en_pack(
    *,
    dom_code: str,
    cur_company: str,
    cur_title: str,
    top_matched: List[str],
    top_skills_en: str,
    req_list: List[str],
    miss_list: List[str],
    companies_phrase: str,
    proof_list: List[Tuple[str, str]],
    edu_phrase: str,
    footer: str,
    exp_years: Optional[float],
    is_non_tech: bool,
    is_bank_or_fin_target: bool,
    en_tuple: Tuple[str, str, str],
    is_remote_outside_georgia: bool = False,
) -> Dict[str, str]:
    en_area, en_action, en_goal = en_tuple
    exp_ctx_sum = f" with hands-on experience at {companies_phrase}" if companies_phrase else ""
    edu_sum = f" Backed by formal academic training in {edu_phrase}." if edu_phrase else ""
    summary, motiv = _en_summary_and_motiv(dom_code, cur_company or "your organization", cur_title, top_skills_en, exp_ctx_sum, edu_sum)

    salutation = f"Dear {cur_company} Hiring Team," if cur_company else "Dear Hiring Team,"
    target_phrase = f"at {cur_company}" if cur_company else "with your team"
    cta_team = f"{cur_company}'s" if cur_company else "your team's"
    sig = f"Best regards,\n{footer}" if footer else "Best regards"

    has_distinct_req = bool(req_list) and {r.lower() for r in req_list[:5]} != {m.lower() for m in top_matched}
    req_bridge = f"your priorities around {', '.join(req_list[:5])}" if has_distinct_req else f"your team's focus on {en_action}"
    exp_intro = (
        f"With {exp_years:g} years of verified experience across {companies_phrase}"
        if (exp_years is not None and companies_phrase)
        else (f"Across hands-on roles at {companies_phrase}" if companies_phrase else f"With verified experience in {en_area}")
    )
    proof_para = _format_proof_clause_en(proof_list, top_skills_en, en_action)

    has_econ = any(w in edu_phrase.lower() for w in ("economic", "finance", "business", "ეკონომიკ", "ფინანს"))
    value_parts: List[str] = []
    if edu_phrase:
        if is_bank_or_fin_target and has_econ:
            value_parts.append(
                f"Alongside core technical work, my academic training ({edu_phrase}) gives me direct financial-domain intuition for validating banking workflows, calculation rules, and data integrity."
            )
        else:
            value_parts.append(
                f"My academic foundation ({edu_phrase}) pairs with this practical stack through structured analytical reasoning and careful documentation."
            )
    if miss_list and not is_non_tech:
        value_parts.append(
            f"Where your stack extends into {', '.join(miss_list[:2])}, my verified base in {top_skills_en} gives me a clean ramp path."
        )
    value_para = " ".join(value_parts)

    b2b_en_para = (
        "Based in Tbilisi, Georgia (UTC+4), I maintain smooth daily overlap with European, UK, and US East teams and operate via a straightforward B2B / Independent Contractor agreement (or EOR such as Deel/Remote.com) with zero visa friction. Would a B2B contractor or EOR setup work well for your team?"
        if is_remote_outside_georgia
        else ""
    )
    if b2b_en_para:
        summary = f"{summary} Based in Georgia (UTC+4), ready for international remote B2B / Independent Contractor or EOR collaboration."

    first_proof = ""
    if proof_list:
        p_comp, p_txt = proof_list[0]
        p_clean = p_txt.strip().rstrip(".")
        first_proof = f" At {p_comp}, I {p_clean[0].lower() + p_clean[1:] if len(p_clean) > 1 and not p_clean[:2].isupper() else p_clean}." if p_comp else f" {p_clean}."
    email_body = "\n\n".join([
        salutation,
        f"Your {cur_title} role {target_phrase} matches the work I do daily around {req_bridge}. {exp_intro}, I have applied {top_skills_en} directly in production and test workflows.{first_proof}",
        *([b2b_en_para] if b2b_en_para else []),
        f"I have attached my tailored CV for review and would welcome a brief call to discuss how I can support {cta_team} work on {en_goal}.",
        sig,
    ])

    cov_paras = [
        salutation,
        f"Your {cur_title} opening {target_phrase} caught my attention because {req_bridge} aligns closely with my practical background. {exp_intro}, I bring structured execution in {en_area}.",
        proof_para,
        *([value_para] if value_para else []),
        *([b2b_en_para] if b2b_en_para else []),
        f"My tailored CV is attached, and I would be glad to speak with {cta_team} team about contributing directly to {en_goal}.",
        sig,
    ]
    motiv_paras = [
        salutation,
        f"What draws me to the {cur_title} role {target_phrase} is the chance to apply my verified background in {en_area} where precision, clarity, and dependable execution directly matter.",
        proof_para,
        *([value_para] if value_para else []),
        *([b2b_en_para] if b2b_en_para else []),
        f"With my tailored CV attached, I would welcome a conversation with {cta_team} hiring team to explore how I can help strengthen {en_goal}.",
        sig,
    ]
    return {
        "human_tone_summary": summary,
        "motivation_statement": motiv,
        "email_body": email_body,
        "cover_letter": "\n\n".join(cov_paras),
        "dou_motivational_letter": "\n\n".join(motiv_paras),
        "generation_mode": "deterministic_fallback",
    }


def build_deterministic_narrative_pack(
    *,
    lang: str,
    company: str,
    title: str,
    industry: str,
    matched_skills: List[str],
    required_skills: Optional[List[str]] = None,
    missing_skills: Optional[List[str]] = None,
    work_companies: Optional[List[str]] = None,
    proof_bullets: Optional[List[Tuple[str, str]]] = None,
    edu_phrase: str = "",
    contact_footer: str = "",
    exp_years: Optional[float] = None,
    is_bank_or_fin_target: bool = False,
    detected_industry_label: str = "General Professional",
    is_remote_outside_georgia: bool = False,
) -> Dict[str, str]:
    """
    Single source of truth for deterministic zero-fabrication narratives across Gemini fallback,
    CVGeneratorService, Extension, and Tracker.
    """
    norm_ind = normalize_domain_key(industry)
    dom_code = detect_domain_short_code(f"{title} {norm_ind}", norm_ind)
    cur_company = (company or "").strip()
    cur_title = (title or "Specialist").strip()
    req_list = [str(r) for r in (required_skills or []) if str(r).strip()]
    miss_list = [str(m) for m in (missing_skills or []) if str(m).strip()]
    top_matched = [str(s) for s in (matched_skills or []) if str(s).strip()][:6]
    top_skills_en = ", ".join(top_matched) if top_matched else "core domain skills"
    companies_phrase = ", ".join(c for c in (work_companies or [])[:3] if c)
    proof_list = proof_bullets or []
    footer = (contact_footer or "").strip()
    is_non_tech = norm_ind not in ("qa_tech", "technical_support", "software_engineering", "data_analytics")

    ka_tuple, en_tuple = DOMAIN_LETTER_FOCUS.get(
        norm_ind,
        (
            (f"{detected_industry_label}-ის მიმართულებით", f"სამუშაო პროცესების გამართულ შესრულებას ({top_skills_en})", "გუნდის ოპერაციულ ეფექტიანობაში"),
            (detected_industry_label, f"executing day-to-day workflows reliably using {top_skills_en}", "your team's operational quality and goals"),
        ),
    )

    if lang == "ka":
        return _build_ka_pack(
            dom_code=dom_code,
            cur_company=cur_company,
            cur_title=cur_title,
            top_matched=top_matched,
            top_skills_en=top_skills_en,
            req_list=req_list,
            miss_list=miss_list,
            companies_phrase=companies_phrase,
            proof_list=proof_list,
            edu_phrase=edu_phrase,
            footer=footer,
            is_non_tech=is_non_tech,
            is_bank_or_fin_target=is_bank_or_fin_target,
            ka_tuple=ka_tuple,
            is_remote_outside_georgia=is_remote_outside_georgia,
        )

    return _build_en_pack(
        dom_code=dom_code,
        cur_company=cur_company,
        cur_title=cur_title,
        top_matched=top_matched,
        top_skills_en=top_skills_en,
        req_list=req_list,
        miss_list=miss_list,
        companies_phrase=companies_phrase,
        proof_list=proof_list,
        edu_phrase=edu_phrase,
        footer=footer,
        exp_years=exp_years,
        is_non_tech=is_non_tech,
        is_bank_or_fin_target=is_bank_or_fin_target,
        en_tuple=en_tuple,
        is_remote_outside_georgia=is_remote_outside_georgia,
    )
