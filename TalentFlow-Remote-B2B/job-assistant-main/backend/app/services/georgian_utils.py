"""Native Georgian (ka) grammar declension, professional skill/role/degree glossary, and offline localization helpers."""

import re
from typing import Any, Dict, List, Optional, Tuple

_GEORGIAN_CHAR_RE = re.compile(r"[\u10A0-\u10FF]")
_LATIN_VOWELS = frozenset("aeiouyAEIOUY")
_KA_COMMON_I_NOUNS = (
    "ბანკი",
    "ცენტრი",
    "ჯგუფი",
    "გუნდი",
    "კლინიკა",
    "ჰოლდინგი",
    "ფონდი",
    "სერვისი",
    "პარკი",
    "ქსელი",
    "დეპარტამენტი",
    "სამსახური",
    "ინსტიტუტი",
    "უნივერსიტეტი",
)


def has_georgian_script(text: str) -> bool:
    return bool(_GEORGIAN_CHAR_RE.search(text or ""))


def inflect_georgian_genitive(name: str) -> str:
    """
    Inflects a company or organization name into natural Georgian genitive (`-ის` / `-ს`),
    avoiding ungrammatical forms like `მაგთი-ის` or `თიბისი-ის`.

    Examples:
    - `მაგთი` -> `მაგთის`
    - `თიბისი` -> `თიბისის`
    - `ლიბერთი ბანკი` -> `ლიბერთი ბანკის`
    - `საქართველო` -> `საქართველოს`
    - `კომპანია` -> `კომპანიის`
    - `GenofIT` -> `GenofIT-ის`
    - `Glovo` -> `Glovo-ს`
    """
    clean = (name or "").strip().rstrip(".,;:")
    if not clean:
        return ""
    last_char = clean[-1]
    if _GEORGIAN_CHAR_RE.match(last_char):
        if clean.endswith("ია"):
            return f"{clean[:-1]}ის"
        if last_char in ("ი", "ო", "უ", "ა", "ე"):
            return f"{clean}ს"
        return f"{clean}ის"
    # Latin / foreign brand names: hyphenated -ს after vowels, -ის after consonants
    if last_char in _LATIN_VOWELS:
        return f"{clean}-ს"
    return f"{clean}-ის"


def inflect_georgian_in(name: str) -> str:
    """
    Inflects a company or organization name into natural Georgian inessive (`-ში`):
    - `მაგთი` -> `მაგთიში`
    - `ლიბერთი ბანკი` -> `ლიბერთი ბანკში`
    - `საქართველო` -> `საქართველოში`
    - `ProCredit` -> `ProCredit-ში`
    """
    clean = (name or "").strip().rstrip(".,;:")
    if not clean:
        return ""
    last_char = clean[-1]
    if _GEORGIAN_CHAR_RE.match(last_char):
        last_word = clean.split()[-1]
        if last_word in _KA_COMMON_I_NOUNS and last_word.endswith("ი"):
            return f"{clean[:-1]}ში"
        return f"{clean}ში"
    return f"{clean}-ში"


# Expanded Georgian professional terminology glossary (~95 entries).
# Universal technical acronyms (SQL, Jira, Active Directory, CRM, Excel, TCP/IP, VPN, Linux, IFRS, SAP)
# remain cleanly recognizable in Latin while role/process concepts localize naturally into Georgian.
GEORGIAN_SKILL_TRANSLATIONS: Dict[str, str] = {
    # Hospitality & Front Office
    "Front Desk": "მიმღების (Front Desk) მართვა",
    "Receptionist": "ადმინისტრატორი / რეცეფციონისტი",
    "Opera PMS": "Opera PMS სისტემები",
    "Fidelio": "Fidelio სასტუმროს პროგრამა",
    "Guest Relations": "სტუმრებთან ურთიერთობა",
    "Check-In": "სტუმრების რეგისტრაცია (Check-in / Check-out)",
    "Check-Out": "სტუმრების გაწერა (Check-out)",
    "Reservations": "ჯავშნების მართვა (Booking / Expedia)",
    "Hospitality": "სტუმარმასპინძლობის სტანდარტები",
    "Concierge": "კონსიერჟის სერვისი",
    "Night Audit": "ღამის აუდიტი",
    "Phone Etiquette": "სატელეფონო ეტიკეტი",
    # Customer Service & Support
    "Customer Service": "მომხმარებელთა მომსახურება",
    "Customer Support": "მომხმარებელთა მხარდაჭერა",
    "Client Care": "კლიენტთა მომსახურება",
    "Zendesk": "Zendesk / CRM სისტემები",
    "Intercom": "Intercom მომხმარებელთა ჩატი",
    "Salesforce": "Salesforce CRM",
    "CRM": "CRM ბაზებთან მუშაობა",
    "Live Chat": "ონლაინ ჩატი და სატელეფონო კომუნიკაცია",
    "Conflict Resolution": "კონფლიქტური სიტუაციების მართვა",
    "De-escalation": "რთული მომართვების დეესკალაცია",
    "Email Support": "ელექტრონული ფოსტით მხარდაჭერა",
    "Call Center": "ქოლ-ცენტრის ოპერაციები",
    "Ticketing": "თიქეთინგის სისტემების მართვა",
    "SLA": "SLA სტანდარტების დაცვა",
    "CSAT": "მომხმარებელთა კმაყოფილების (CSAT) მართვა",
    "Onboarding": "მომხმარებელთა / თანამშრომელთა ონბორდინგი",
    "KYC": "KYC ვერიფიკაციის პროცესები",
    # IT Support & Systems Administration
    "Technical Support": "ტექნიკური მხარდაჭერა",
    "IT Support": "IT მხარდაჭერა",
    "Helpdesk": "Helpdesk მხარდაჭერა",
    "Service Desk": "Service Desk ოპერაციები",
    "Active Directory": "Active Directory ადმინისტრირება",
    "Windows Server": "Windows Server ადმინისტრირება",
    "Office 365": "Microsoft 365 / Office 365 მართვა",
    "Microsoft 365": "Microsoft 365 ადმინისტრირება",
    "Intune": "Microsoft Intune მოწყობილობების მართვა",
    "Network Troubleshooting": "ქსელური ხარვეზების დიაგნოსტიკა (TCP/IP, DNS, VPN)",
    "Hardware Troubleshooting": "ტექნიკისა და პერიფერიის დიაგნოსტიკა",
    "Remote Desktop": "დისტანციური ტექნიკური მხარდაჭერა (RDP / AnyDesk)",
    "Incident Management": "ინციდენტების მართვა და ესკალაცია",
    "System Administration": "სისტემური ადმინისტრირება",
    "ITIL": "ITIL პროცესების მართვა",
    "ServiceNow": "ServiceNow თიქეთინგი",
    "Jira Service Management": "Jira Service Management",
    "Linux": "Linux სისტემებთან მუშაობა",
    "TCP/IP": "TCP/IP ქსელური პროტოკოლები",
    "VPN": "VPN კავშირების კონფიგურაცია",
    "DNS": "DNS / DHCP ქსელური სერვისები",
    "Backup": "სარეზერვო ასლების (Backup) მართვა",
    "Virtualization": "ვირტუალიზაცია (VMware / Hyper-V)",
    # Healthcare
    "Patient Coordinator": "პაციენტთა კოორდინაცია",
    "Medical Receptionist": "სამედიცინო რეგისტრატორი",
    "EMR": "ელექტრონული სამედიცინო ისტორიები (EMR/EHR)",
    "EHR": "ელექტრონული სამედიცინო ჩანაწერები (EHR)",
    "Health Insurance": "სამედიცინო დაზღვევასთან მუშაობა",
    "Appointment Scheduling": "ექიმთან ვიზიტების დაგეგმვა",
    "Patient Registration": "პაციენტთა რეგისტრაცია",
    "Medical Billing": "სამედიცინო ბილინგი",
    # Finance & Accounting
    "Accounting": "ბუღალტრული აღრიცხვა",
    "Financial Analysis": "ფინანსური ანალიზი",
    "Bookkeeping": "პირველადი ბუღალტერია",
    "IFRS": "IFRS საერთაშორისო სტანდარტები",
    "Oris": "Oris საბუღალტრო პროგრამა",
    "1C Accounting": "1C ბუღალტერია",
    "Financial Modeling": "ფინანსური მოდელირება",
    "Audit": "ფინანსური აუდიტი",
    "Tax": "საგადასახადო აღრიცხვა (RS.ge)",
    "Budgeting": "ბიუჯეტირება და პროგნოზირება",
    "Reconciliation": "ანგარიშსწორების შედარება",
    "Accounts Payable": "კრედიტორული დავალიანებების მართვა",
    "Accounts Receivable": "დებიტორული დავალიანებების მართვა",
    "Payroll": "სახელფასო უწყისების აღრიცხვა",
    # Logistics & Supply Chain
    "Logistics": "ლოჯისტიკის მართვა",
    "Supply Chain": "მიწოდების ჯაჭვის კოორდინაცია",
    "Procurement": "შესყიდვების მართვა",
    "Warehouse": "საწყობის ოპერაციები (WMS)",
    "Inventory": "მარაგების კონტროლი",
    "Customs": "საბაჟო დოკუმენტაცია",
    "Freight": "საერთაშორისო გადაზიდვები",
    "Dispatch": "ტრანსპორტის დისპეტჩერიზაცია",
    "Incoterms": "Incoterms საერთაშორისო პირობები",
    # Marketing, Sales, HR & Legal
    "Digital Marketing": "ციფრული მარკეტინგი",
    "Content Marketing": "კონტენტ-მარკეტინგი",
    "Copywriting": "ქოფირაითინგი",
    "SMM": "სოციალური მედიის მართვა (SMM)",
    "SEO": "SEO ოპტიმიზაცია",
    "B2B Sales": "B2B გაყიდვები",
    "Lead Generation": "ლიდების გენერაცია",
    "Negotiation": "მოლაპარაკებების წარმოება",
    "Recruiting": "რეკრუტინგი და კადრების შერჩევა",
    "Talent Acquisition": "ტალანტების მოზიდვა",
    "Human Resources": "ადამიანური რესურსების მართვა (HR)",
    "HRIS": "HRIS სისტემების ადმინისტრირება",
    "Public Administration": "საჯარო ადმინისტრირება",
    "Legal Research": "სამართლებრივი კვლევა",
    "Compliance": "შესაბამისობის კონტროლი (Compliance)",
    "Contract Drafting": "ხელშეკრულებების შედგენა და ანალიზი",
    "Project Management": "პროექტების მართვა",
    # QA, Engineering & Data
    "Playwright": "Playwright ტესტირების ავტომატიზაცია",
    "Python": "Python პროგრამირება",
    "TypeScript": "TypeScript / JavaScript",
    "REST API": "REST API ტესტირება",
    "Docker": "Docker & CI/CD ინფრასტრუქტურა",
    "Manual Testing": "მანუალური ტესტირება",
    "QA Automation": "QA ავტომატიზაცია",
    "Test Design": "ტესტ-დიზაინი და ტესტ-ქეისები",
    "Data Quality": "მონაცემთა ხარისხის კონტროლი",
    "Data Validation": "მონაცემთა ვალიდაცია და ანალიზი",
    "Requirements Analysis": "მოთხოვნების და ბიზნეს-პროცესების ანალიზი",
    "Business Process Analysis": "ბიზნეს-პროცესების ანალიზი",
    "Statistics": "სტატისტიკა",
    "Econometrics": "ეკონომეტრიკა",
    "Financial Markets": "ფინანსური ბაზრები",
    "Macroeconomic Policy": "მაკროეკონომიკური პოლიტიკა",
    "Empirical Analysis": "ემპირიული ანალიზი",
    "Financial Logic": "ფინანსური ანალიზი და ლოგიკა",
    "SQL": "SQL მონაცემთა ბაზები",
    "PostgreSQL": "PostgreSQL მონაცემთა ბაზები",
    "Agile": "Agile / Scrum მეთოდოლოგია",
    "Scrum": "Scrum გუნდური მუშაობა",
    "Jira": "Jira ამოცანების მართვა",
    "Git": "Git ვერსიების კონტროლი",
}

_ROLE_PHRASE_MAP_KA: Tuple[Tuple[str, str], ...] = (
    ("Software QA Intern", "Software QA სტაჟიორი"),
    ("QA Automation Engineer", "QA ავტომატიზაციის ინჟინერი"),
    ("QA Test Engineer", "QA ტესტირების ინჟინერი"),
    ("Junior QA Engineer", "უმცროსი QA ინჟინერი"),
    ("Manual QA Specialist", "მანუალური QA სპეციალისტი"),
    ("QA Intern", "QA სტაჟიორი"),
    ("QA Specialist", "QA სპეციალისტი"),
    ("QA Engineer", "QA ინჟინერი"),
    ("IT Support Engineer", "IT მხარდაჭერის ინჟინერი"),
    ("IT Support Specialist", "IT მხარდაჭერის სპეციალისტი"),
    ("Technical Support Engineer", "ტექნიკური მხარდაჭერის ინჟინერი"),
    ("Technical Support Specialist", "ტექნიკური მხარდაჭერის სპეციალისტი"),
    ("Helpdesk Specialist", "Helpdesk სპეციალისტი"),
    ("Service Desk Specialist", "Service Desk სპეციალისტი"),
    ("System Administrator", "სისტემური ადმინისტრატორი"),
    ("Network Administrator", "ქსელის ადმინისტრატორი"),
    ("Customer Service Specialist", "მომხმარებელთა მომსახურების სპეციალისტი"),
    ("Customer Support Specialist", "მომხმარებელთა მხარდაჭერის სპეციალისტი"),
    ("Call Center Operator", "ქოლ-ცენტრის ოპერატორი"),
    ("Front Desk Receptionist", "მიმღების რეცეფციონისტი (Front Desk)"),
    ("Patient Coordinator", "პაციენტთა კოორდინატორი"),
    ("Medical Receptionist", "სამედიცინო რეგისტრატორი"),
    ("Financial Analyst", "ფინანსური ანალიტიკოსი"),
    ("Chief Accountant", "მთავარი ბუღალტერი"),
    ("Accountant", "ბუღალტერი"),
    ("Logistics Coordinator", "ლოჯისტიკის კოორდინატორი"),
    ("Supply Chain Specialist", "მიწოდების ჯაჭვის სპეციალისტი"),
    ("Procurement Specialist", "შესყიდვების სპეციალისტი"),
    ("Digital Marketing Specialist", "ციფრული მარკეტინგის სპეციალისტი"),
    ("HR Specialist", "HR სპეციალისტი"),
    ("Talent Acquisition Specialist", "რეკრუტინგის სპეციალისტი"),
    ("Data Analyst", "მონაცემთა ანალიტიკოსი"),
    ("Business Analyst", "ბიზნეს-ანალიტიკოსი"),
    ("Software Engineer", "პროგრამული უზრუნველყოფის ინჟინერი"),
    ("Backend Developer", "Backend დეველოპერი"),
    ("Frontend Developer", "Frontend დეველოპერი"),
    ("Sales Specialist", "გაყიდვების სპეციალისტი"),
    ("Account Manager", "კლიენტებთან ურთიერთობის მენეჯერი"),
    ("Legal Counsel", "იურისტი"),
    ("Operations Specialist", "ოპერაციების სპეციალისტი"),
)

_DEGREE_PHRASE_MAP_KA: Tuple[Tuple[str, str], ...] = (
    ("M.Sc. in Economics", "ეკონომიკის მაგისტრი (M.Sc.)"),
    ("B.Sc. in Economics", "ეკონომიკის ბაკალავრი (B.Sc.)"),
    ("MSc in Economics", "ეკონომიკის მაგისტრი (M.Sc.)"),
    ("BSc in Economics", "ეკონომიკის ბაკალავრი (B.Sc.)"),
    ("Bachelor of Science in Computer Science", "კომპიუტერული მეცნიერების ბაკალავრი"),
    ("Bachelor of Computer Science", "კომპიუტერული მეცნიერების ბაკალავრი"),
    ("Bachelor of Business Administration", "ბიზნესის ადმინისტრირების ბაკალავრი"),
    ("Master of Business Administration", "ბიზნესის ადმინისტრირების მაგისტრი (MBA)"),
    ("Bachelor of Economics", "ეკონომიკის ბაკალავრი"),
    ("Master of Economics", "ეკონომიკის მაგისტრი"),
    ("Bachelor of Finance", "ფინანსების ბაკალავრი"),
    ("Bachelor of Law", "სამართლის ბაკალავრი"),
    ("Bachelor of Arts", "ჰუმანიტარულ მეცნიერებათა ბაკალავრი"),
    ("Bachelor of Science", "ბაკალავრის ხარისხი (B.Sc.)"),
    ("Master of Science", "მაგისტრის ხარისხი (M.Sc.)"),
    ("Tbilisi State University (TSU)", "თბილისის სახელმწიფო უნივერსიტეტი (თსუ)"),
    ("Tbilisi State University", "თბილისის სახელმწიფო უნივერსიტეტი"),
    ("Information Technology", "ინფორმაციული ტექნოლოგიები"),
    ("Computer Science", "კომპიუტერული მეცნიერება"),
    ("Software Engineering", "პროგრამული ინჟინერია"),
    ("Economics", "ეკონომიკა"),
    ("Finance", "ფინანსები"),
    ("Business Administration", "ბიზნესის ადმინისტრირება"),
    ("Bachelor", "ბაკალავრი"),
    ("Master", "მაგისტრი"),
)


def localize_skill_ka(skill: str) -> str:
    """Translates a skill name into natural Georgian while preserving universal acronyms."""
    s = (skill or "").strip()
    if not s or has_georgian_script(s):
        return s
    if s in GEORGIAN_SKILL_TRANSLATIONS:
        return GEORGIAN_SKILL_TRANSLATIONS[s]
    low = s.lower()
    for k, v in GEORGIAN_SKILL_TRANSLATIONS.items():
        if k.lower() == low:
            return v
    return s


def localize_role_title_ka(title: str) -> str:
    """Deterministic Georgian role/headline localizer used when offline or as safety fallback."""
    text = (title or "").strip()
    if not text or has_georgian_script(text):
        return text
    out = text
    for en_phrase, ka_phrase in _ROLE_PHRASE_MAP_KA:
        out = re.sub(re.escape(en_phrase), ka_phrase, out, flags=re.IGNORECASE)
    if out == text:
        # Generic fallback word-level replacements
        repls: List[Tuple[str, str]] = [
            (r"\bIntern\b", "სტაჟიორი"),
            (r"\bTrainee\b", "სტაჟიორი"),
            (r"\bJunior\b", "უმცროსი"),
            (r"\bSpecialist\b", "სპეციალისტი"),
            (r"\bCoordinator\b", "კოორდინატორი"),
            (r"\bAdministrator\b", "ადმინისტრატორი"),
            (r"\bAnalyst\b", "ანალიტიკოსი"),
            (r"\bManager\b", "მენეჯერი"),
            (r"\bEngineer\b", "ინჟინერი"),
        ]
        for pat, rep in repls:
            out = re.sub(pat, rep, out, flags=re.IGNORECASE)
    return out


def localize_degree_ka(degree: str) -> str:
    """Deterministic Georgian education degree localizer used when offline or as safety fallback."""
    text = (degree or "").strip()
    if not text or has_georgian_script(text):
        return text
    out = text
    for en_phrase, ka_phrase in _DEGREE_PHRASE_MAP_KA:
        out = re.sub(re.escape(en_phrase), ka_phrase, out, flags=re.IGNORECASE)
    return out


_PROFICIENCY_MAP_KA: Tuple[Tuple[str, str], ...] = (
    ("Native / Bilingual", "მშობლიური"),
    ("Native or Bilingual", "მშობლიური"),
    ("Native", "მშობლიური"),
    ("Mother Tongue", "მშობლიური"),
    ("Full Professional Proficiency", "სრული პროფესიული დონე"),
    ("Professional Working Proficiency", "პროფესიული სამუშაო დონე"),
    ("Limited Working Proficiency", "საბაზისო სამუშაო დონე"),
    ("Elementary Proficiency", "საბაზისო დონე"),
    ("Upper-Intermediate", "მაღალი საშუალო"),
    ("Upper Intermediate", "მაღალი საშუალო"),
    ("Pre-Intermediate", "საშუალოზე დაბალი"),
    ("Intermediate", "საშუალო"),
    ("Advanced", "მაღალი"),
    ("Fluent", "თავისუფალი"),
    ("Proficient", "მაღალი დონე"),
    ("Conversational", "სასაუბრო"),
    ("Working Knowledge", "სამუშაო დონე"),
    ("Basic", "საბაზისო"),
    ("Beginner", "დამწყები"),
)

_MONTH_AND_DATE_MAP_KA: Tuple[Tuple[str, str], ...] = (
    (r"\bPresent\b", "დღემდე"),
    (r"\bCurrent\b", "დღემდე"),
    (r"\bExpected\b", "მოსალოდნელი"),
    (r"\bJanuary\b", "იანვარი"),
    (r"\bFebruary\b", "თებერვალი"),
    (r"\bMarch\b", "მარტი"),
    (r"\bApril\b", "აპრილი"),
    (r"\bMay\b", "მაისი"),
    (r"\bJune\b", "ივნისი"),
    (r"\bJuly\b", "ივლისი"),
    (r"\bAugust\b", "აგვისტო"),
    (r"\bSeptember\b", "სექტემბერი"),
    (r"\bOctober\b", "ოქტომბერი"),
    (r"\bNovember\b", "ნოემბერი"),
    (r"\bDecember\b", "დეკემბერი"),
    (r"\bJan\b\.?", "იან"),
    (r"\bFeb\b\.?", "თებ"),
    (r"\bMar\b\.?", "მარ"),
    (r"\bApr\b\.?", "აპრ"),
    (r"\bJun\b\.?", "ივნ"),
    (r"\bJul\b\.?", "ივლ"),
    (r"\bAug\b\.?", "აგვ"),
    (r"\bSep\b\.?", "სექ"),
    (r"\bSept\b\.?", "სექ"),
    (r"\bOct\b\.?", "ოქტ"),
    (r"\bNov\b\.?", "ნოე"),
    (r"\bDec\b\.?", "დეკ"),
)

_LOCATION_MAP_KA: Tuple[Tuple[str, str], ...] = (
    ("Tbilisi, Georgia", "თბილისი, საქართველო"),
    ("Batumi, Georgia", "ბათუმი, საქართველო"),
    ("Kutaisi, Georgia", "ქუთაისი, საქართველო"),
    ("Rustavi, Georgia", "რუსთავი, საქართველო"),
    ("Tbilisi", "თბილისი"),
    ("Batumi", "ბათუმი"),
    ("Kutaisi", "ქუთაისი"),
    ("Georgia", "საქართველო"),
    ("Remote", "დისტანციური"),
    ("Hybrid", "ჰიბრიდული"),
    ("On-site", "ადგილზე"),
    ("Onsite", "ადგილზე"),
)

_EDU_TEXT_MAP_KA: Tuple[Tuple[str, str], ...] = (
    ("Coursework:", "ძირითადი საგნები:"),
    ("Relevant Coursework:", "ძირითადი საგნები:"),
    ("Focus:", "მიმართულება:"),
    ("Specialization:", "სპეციალიზაცია:"),
    ("Thesis:", "სამაგისტრო/სადიპლომო ნაშრომი:"),
    ("Quantitative Economics", "რაოდენობრივი ეკონომიკა"),
    ("Macroeconomic Policy", "მაკროეკონომიკური პოლიტიკა"),
    ("Microeconomic Policy", "მიკროეკონომიკური პოლიტიკა"),
    ("Macroeconomics", "მაკროეკონომიკა"),
    ("Microeconomics", "მიკროეკონომიკა"),
    ("Financial Markets", "ფინანსური ბაზრები"),
    ("Financial Logic", "ფინანსური ლოგიკა"),
    ("Financial Analysis", "ფინანსური ანალიზი"),
    ("Empirical Analysis", "ემპირიული ანალიზი"),
    ("Business Process Analysis", "ბიზნეს-პროცესების ანალიზი"),
    ("Data Analysis", "მონაცემთა ანალიზი"),
    ("Applied Statistics", "გამოყენებითი სტატისტიკა"),
    ("Probability Theory", "ალბათობის თეორია"),
    ("Statistics", "სტატისტიკა"),
    ("Econometrics", "ეკონომეტრიკა"),
    ("Public Finance", "საჯარო ფინანსები"),
    ("Public Policy", "საჯარო პოლიტიკა"),
    ("Public Administration", "საჯარო ადმინისტრირება"),
    ("International Economics", "საერთაშორისო ეკონომიკა"),
    ("Monetary Policy", "მონეტარული პოლიტიკა"),
    ("Accounting", "ბუღალტრული აღრიცხვა"),
    ("Finance", "ფინანსები"),
    ("Economics", "ეკონომიკა"),
    ("Mathematics", "მათემატიკა"),
    ("Banking", "საბანკო საქმე"),
)

_ORG_PREFIX_STRIP_RE = re.compile(
    r"^(?:სახელმწიფო\s+საქვეუწყებო\s+დაწესებულება\s*[-–—]\s*|"
    r"სსიპ\s*[-–—]\s*|"
    r"ა\(ა\)იპ\s*[-–—]\s*|"
    r"შპს\s+[\"„]?|"
    r"სს\s+[\"„]?)",
    re.IGNORECASE,
)


def localize_proficiency_ka(proficiency: str) -> str:
    """Translates English language proficiency labels into natural Georgian."""
    text = (proficiency or "").strip()
    if not text or has_georgian_script(text):
        return text
    out = text
    for en_lbl, ka_lbl in _PROFICIENCY_MAP_KA:
        out = re.sub(re.escape(en_lbl), ka_lbl, out, flags=re.IGNORECASE)
    return out


def localize_date_ka(date_str: str) -> str:
    """Translates English month names and Present/Current into natural Georgian."""
    text = (date_str or "").strip()
    if not text:
        return text
    out = text
    for pat, ka_val in _MONTH_AND_DATE_MAP_KA:
        out = re.sub(pat, ka_val, out, flags=re.IGNORECASE)
    return out


def localize_location_ka(loc: str) -> str:
    """Translates common English location strings (Tbilisi, Georgia, Remote) into Georgian."""
    text = (loc or "").strip()
    if not text or has_georgian_script(text):
        return text
    out = text
    for en_loc, ka_loc in _LOCATION_MAP_KA:
        out = re.sub(rf"\b{re.escape(en_loc)}\b", ka_loc, out, flags=re.IGNORECASE)
    return out


def localize_education_text_ka(text: str) -> str:
    """Translates English education coursework/focus/degree fragments into Georgian."""
    raw = (text or "").strip()
    if not raw or has_georgian_script(raw):
        return raw
    out = localize_degree_ka(raw)
    for en_term, ka_term in _EDU_TEXT_MAP_KA:
        out = re.sub(re.escape(en_term), ka_term, out, flags=re.IGNORECASE)
    return out


def shorten_org_name_ka(company: str) -> Tuple[str, str]:
    """
    Returns `(display_name, short_ref_genitive)` so long Georgian public-sector organization names
    are not awkwardly repeated 4 times in a single cover letter.

    Example:
    - 'სახელმწიფო საქვეუწყებო დაწესებულება - გარემოსდაცვითი ზედამხედველობის დეპარტამენტი'
      -> ('გარემოსდაცვითი ზედამხედველობის დეპარტამენტი', 'დეპარტამენტის')
    """
    clean = (company or "").strip().rstrip(".,;:")
    if not clean:
        return "", "ორგანიზაციის"
    display = _ORG_PREFIX_STRIP_RE.sub("", clean).strip().strip('„"”') or clean
    low = display.lower()
    for noun, gen in (
        ("დეპარტამენტი", "დეპარტამენტის"),
        ("სააგენტო", "სააგენტოს"),
        ("სამინისტრო", "სამინისტროს"),
        ("სამსახური", "სამსახურის"),
        ("ბანკი", "ბანკის"),
        ("კლინიკა", "კლინიკის"),
        ("უნივერსიტეტი", "უნივერსიტეტის"),
        ("ცენტრი", "ცენტრის"),
    ):
        if low.endswith(noun):
            return display, gen
    return display, "ორგანიზაციის" if len(display) > 35 else inflect_georgian_genitive(display)


_BULLET_TOOL_CATALOG: Tuple[Tuple[str, str], ...] = (
    ("PostgreSQL", "postgresql"),
    ("SQL", "sql"),
    ("Python", "python"),
    ("Excel", "excel"),
    ("Power BI", "power bi"),
    ("Tableau", "tableau"),
    ("Jira", "jira"),
    ("Postman", "postman"),
    ("REST API", "rest api"),
    ("GitHub Actions", "github actions"),
    ("Git", "git"),
    ("Docker", "docker"),
    ("Linux", "linux"),
    ("Active Directory", "active directory"),
    ("Microsoft 365", "microsoft 365"),
    ("CRM", "crm"),
    ("Zendesk", "zendesk"),
    ("SAP", "sap"),
    ("1C", "1c"),
    ("Oris", "oris"),
    ("Playwright", "playwright"),
    ("Selenium", "selenium"),
)

_QA_ONLY_BULLET_TOOLS = frozenset({"Playwright", "Selenium", "Postman", "GitHub Actions", "Docker"})

_BULLET_PATTERNS_KA: Tuple[Tuple[Tuple[str, ...], str, Optional[str]], ...] = (
    (
        ("specification", "business rules", "functional", "requirements", "policy management"),
        "ფუნქციური და ბიზნეს-მოთხოვნების ანალიზი, სტრუქტურირებული დოკუმენტაციისა და სამუშაო სცენარების მომზადება{num}{tools}.",
        None,
    ),
    (
        ("financial", "banking", "calculation", "reconcil", "accounting", "ifrs"),
        "ფინანსური და ბიზნეს-ლოგიკის მონაცემების ანალიზი, გამოთვლების სიზუსტისა და ანგარიშგების შემოწმება{num}{tools}.",
        None,
    ),
    (
        ("python", "parsing", "script", "data", "report", "metric", "dashboard"),
        "მონაცემთა დამუშავება, ანალიტიკური შემოწმება და სტრუქტურირებული ანგარიშების მომზადება{tools}{num}.",
        None,
    ),
    (
        ("jira", "defect", "bug", "incident", "ticket", "escalation"),
        "სისტემური ხარვეზებისა და სამუშაო ამოცანების აღრიცხვა, დოკუმენტირება და გადაწყვეტის მონიტორინგი{tools}{num}.",
        "ხარვეზების დოკუმენტირება, პრიორიტეტიზაცია და გადამოწმება{tools}{num}.",
    ),
    (
        ("customer", "client", "guest", "patient", "support", "helpdesk"),
        "მომხმარებელთა მომართვების ოპერატიული დამუშავება, კონსულტაცია და ჩანაწერების წარმოება{tools}{num}.",
        None,
    ),
    (
        ("collaborat", "stakeholder", "cross-functional", "team", "agile", "scrum"),
        "გუნდური კოორდინაცია დაინტერესებულ მხარეებთან, სამუშაო პროცესებისა და დოკუმენტაციის თანმიმდევრული წარმართვა{tools}.",
        None,
    ),
    (
        ("api", "postman", "json", "http", "endpoint"),
        "სისტემური ინტერფეისებისა და მონაცემთა მიმოცვლის (API/JSON) სიზუსტის შემოწმება{tools}{num}.",
        None,
    ),
    (
        ("test", "regression", "automat", "playwright", "selenium"),
        "სისტემის მუშაობის სტრუქტურირებული შემოწმება, მონაცემთა ვალიდაცია და ხარისხის კონტროლი{tools}{num}.",
        "ფუნქციური და რეგრესიული ტესტირების დაგეგმვა და შესრულება{tools}{num}.",
    ),
)


def _extract_bullet_tools(low: str, target_domain: str) -> str:
    skip_qa = target_domain not in ("qa_tech", "software_engineering")
    tools: List[str] = []
    for label, kw in _BULLET_TOOL_CATALOG:
        if kw in low and label not in tools and not (skip_qa and label in _QA_ONLY_BULLET_TOOLS):
            tools.append(label)
    if "PostgreSQL" in tools and "SQL" in tools:
        tools.remove("SQL")
    return f" ({', '.join(tools[:3])})" if tools else ""


def localize_bullet_ka(bullet: str, target_domain: str = "general_professional") -> str:
    """
    Offline factual Georgian reframer/localizer for English CV bullets when LLM is unavailable.
    Preserves verified numbers and universal tools (SQL, PostgreSQL, Python, Jira, Excel, etc.)
    without fabricating facts or leaving raw English sentences inside a Georgian CV.
    """
    raw = (bullet or "").strip()
    if not raw:
        return ""
    if len(_GEORGIAN_CHAR_RE.findall(raw)) >= 15 and len(re.findall(r"[A-Za-z]{2,}", raw)) < 5:
        return raw

    low = raw.lower()
    nums = re.findall(r"\b\d+(?:[.,]\d+)?%?\+?\b", raw)
    num_tag = f" ({nums[0]})" if nums else ""
    tools_clause = _extract_bullet_tools(low, target_domain)

    if any(w in low for w in ("postgresql", "sql", "database", "backend records", "data consistency")):
        db_tool = "PostgreSQL/SQL" if "postgresql" in low else "SQL"
        return f"{db_tool} მოთხოვნების საშუალებით მონაცემთა ბაზების ჩანაწერების სიზუსტისა და თანმიმდევრულობის შემოწმება{num_tag}."

    for keywords, generic_tpl, qa_tpl in _BULLET_PATTERNS_KA:
        if any(w in low for w in keywords):
            tpl = qa_tpl if (target_domain == "qa_tech" and qa_tpl) else generic_tpl
            return tpl.format(num=num_tag, tools=tools_clause)

    return f"სამუშაო პროცესების ანალიზი, მონაცემთა სიზუსტის შემოწმება და სტრუქტურირებული დოკუმენტაციის წარმოება{tools_clause}{num_tag}."


_KNOWN_KA_NAME_TOKENS: Dict[str, str] = {
    "giorgi": "გიორგი",
    "george": "გიორგი",
    "nino": "ნინო",
    "davit": "დავით",
    "david": "დავით",
    "dato": "დათო",
    "luka": "ლუკა",
    "mariam": "მარიამ",
    "mari": "მარი",
    "ana": "ანა",
    "anna": "ანა",
    "irakli": "ირაკლი",
    "levan": "ლევან",
    "levani": "ლევანი",
    "nika": "ნიკა",
    "nikoloz": "ნიკოლოზ",
    "tamar": "თამარ",
    "tamari": "თამარი",
    "tako": "თაკო",
    "sopo": "სოფო",
    "sopho": "სოფო",
    "sandro": "სანდრო",
    "aleksandre": "ალექსანდრე",
    # Preserve the established CV example spelling without changing Georgian x → ხ.
    "example": "ექამპლე",
    "alexander": "ალექსანდრე",
    "zurab": "ზურაბ",
    "zura": "ზურა",
    "khatia": "ხატია",
    "salome": "სალომე",
    "elene": "ელენე",
    "keti": "ქეთი",
    "ketevan": "ქეთევან",
    "tengo": "თენგო",
    "tornike": "თორნიკე",
    "beka": "ბექა",
    "lasha": "ლაშა",
    "giga": "გიგა",
    "goga": "გოგა",
    "saba": "საბა",
    "vakhtang": "ვახტანგ",
    "temur": "თემურ",
    "mikheil": "მიხეილ",
    "misha": "მიშა",
    "shakiashvili": "შაკიაშვილი",
}

_LATIN_TO_KA_MULTI: Tuple[Tuple[str, str], ...] = (
    ("shvili", "შვილი"),
    ("tskh", "ცხ"),
    ("tchk", "ჭკ"),
    ("tch", "ჭ"),
    ("sh", "შ"),
    ("ch", "ჩ"),
    ("ts", "ც"),
    ("dz", "ძ"),
    ("gh", "ღ"),
    ("kh", "ხ"),
    ("zh", "ჟ"),
    ("ph", "ფ"),
    ("th", "თ"),
)

_LATIN_TO_KA_SINGLE: Dict[str, str] = {
    "a": "ა", "b": "ბ", "g": "გ", "d": "დ", "e": "ე", "v": "ვ", "z": "ზ",
    "t": "ტ", "i": "ი", "k": "კ", "l": "ლ", "m": "მ", "n": "ნ", "o": "ო",
    "p": "პ", "r": "რ", "s": "ს", "u": "უ", "f": "ფ", "q": "ყ", "y": "ყ",
    "c": "ც", "j": "ჯ", "h": "ჰ", "w": "ვ", "x": "ხ",
}


def transliterate_name_to_ka(full_name: str) -> str:
    """
    Transliterates a Latin-script Georgian person's name into natural Georgian script
    (e.g., 'GIORGI SHAKIASHVILI' -> 'გიორგი შაკიაშვილი'). Preserves existing Georgian script verbatim.
    """
    clean = (full_name or "").strip()
    if not clean or has_georgian_script(clean):
        return clean
    if clean.lower() in ("candidate", "user", "unknown"):
        return clean

    out_words: List[str] = []
    for raw_word in clean.split():
        low = raw_word.lower()
        if low in _KNOWN_KA_NAME_TOKENS:
            out_words.append(_KNOWN_KA_NAME_TOKENS[low])
            continue
        buf: List[str] = []
        i = 0
        while i < len(low):
            matched = False
            for seq, ka_ch in _LATIN_TO_KA_MULTI:
                if low.startswith(seq, i):
                    buf.append(ka_ch)
                    i += len(seq)
                    matched = True
                    break
            if matched:
                continue
            ch = low[i]
            buf.append(_LATIN_TO_KA_SINGLE.get(ch, ch))
            i += 1
        out_words.append("".join(buf))
    return " ".join(out_words)


def resolve_candidate_name_for_lang(
    candidate: Dict[str, Any],
    lang: str,
    profile_ka: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Resolves the candidate's display/signature name in the target language.
    For Georgian (`ka`): prefers candidate's saved `profile_ka.full_name`, else transliterates cleanly
    (e.g., 'GIORGI SHAKIASHVILI' -> 'გიორგი შაკიაშვილი').
    """
    raw_en = str(candidate.get("full_name") or "").strip() or "Candidate"
    if (lang or "en").strip().lower() != "ka":
        return raw_en
    if isinstance(profile_ka, dict):
        ka_name = str(profile_ka.get("full_name") or "").strip()
        if ka_name:
            return ka_name
    cand_ka = str(candidate.get("full_name_ka") or "").strip()
    if cand_ka:
        return cand_ka
    return transliterate_name_to_ka(raw_en) or raw_en


def build_georgian_profile_draft(
    gt: Dict[str, Any],
    *,
    use_llm: bool = True,
    user_id: Optional[int] = None,
) -> Tuple[Dict[str, Any], str]:
    """
    Auto-translates the candidate's English/primary ground truth profile into a fully editable
    Georgian profile (`profile_ka`) using live LLM when available or complete deterministic localization offline.
    Returns `(profile_ka_dict, generation_mode)`.
    """
    raw_cand = gt.get("candidate")
    cand: Dict[str, Any] = dict(raw_cand) if isinstance(raw_cand, dict) else {}
    raw_sk_obj = gt.get("skills")
    skills_obj: Dict[str, Any] = dict(raw_sk_obj) if isinstance(raw_sk_obj, dict) else {}
    raw_skills = [str(s).strip() for s in (skills_obj.get("core") or []) if str(s).strip()]
    raw_wh = [dict(w) for w in (gt.get("work_history") or []) if isinstance(w, dict)]
    raw_edu = [dict(e) for e in (gt.get("education") or []) if isinstance(e, dict)]
    raw_proj = [dict(p) for p in (gt.get("projects") or []) if isinstance(p, dict)]
    raw_langs_val = cand.get("languages")
    raw_langs: List[Any] = list(raw_langs_val) if isinstance(raw_langs_val, list) else []
    raw_ps = gt.get("parsed_skills_taxonomy")
    ps: Dict[str, Any] = dict(raw_ps) if isinstance(raw_ps, dict) else {}
    industry = str(ps.get("target_industry") or "general_professional")

    raw_loc = cand.get("location")
    if isinstance(raw_loc, dict):
        loc_en = ", ".join(p for p in (str(raw_loc.get("city") or "").strip(), str(raw_loc.get("country") or "").strip()) if p)
    else:
        loc_en = str(raw_loc or "").strip()

    full_name_ka = transliterate_name_to_ka(str(cand.get("full_name") or "").strip())
    location_ka = localize_location_ka(loc_en)
    headline_en = str(cand.get("headline") or ps.get("primary_role") or "").strip()
    summary_en = str(cand.get("summary") or "").strip()

    from .gemini_service import gemini_service

    generation_mode = "llm" if (use_llm and gemini_service.is_available) else "deterministic_fallback"
    loc_pack: Dict[str, Any] = gemini_service.localize_cv_to_georgian(
        headline=headline_en,
        skills=raw_skills,
        work_history=raw_wh,
        education=raw_edu,
        projects=raw_proj,
        industry=industry,
        user_id=user_id,
    )

    ka_name_map = {
        "georgian": "ქართული",
        "english": "ინგლისური",
        "russian": "რუსული",
        "german": "გერმანული",
        "french": "ფრანგული",
        "spanish": "ესპანური",
        "ukrainian": "უკრაინული",
    }
    langs_ka: List[Dict[str, str]] = []
    for item in raw_langs:
        if isinstance(item, dict):
            lname = str(item.get("language") or item.get("name") or "").strip()
            lprof = str(item.get("proficiency") or item.get("level") or "").strip()
            if lname:
                langs_ka.append({
                    "language": ka_name_map.get(lname.lower(), lname),
                    "proficiency": localize_proficiency_ka(lprof),
                })

    summary_ka = ""
    if summary_en:
        summary_ka = summary_en if has_georgian_script(summary_en) else localize_bullet_ka(summary_en, target_domain=industry)
    else:
        raw_edu_ka = loc_pack.get("education")
        edu_list_ka: List[Any] = list(raw_edu_ka) if isinstance(raw_edu_ka, list) else []
        deg0 = str(edu_list_ka[0].get("degree") or "") if edu_list_ka and isinstance(edu_list_ka[0], dict) else ""
        inst0 = str(edu_list_ka[0].get("institution") or "") if edu_list_ka and isinstance(edu_list_ka[0], dict) else ""
        raw_sk_ka = loc_pack.get("skills")
        sk_list_ka: List[Any] = list(raw_sk_ka) if isinstance(raw_sk_ka, list) else []
        top_sk_ka = ", ".join(str(x) for x in sk_list_ka[:6])
        edu_part = f" აკადემიური განათლება: {deg0} ({inst0})." if deg0 and inst0 else (f" აკადემიური განათლება: {deg0}." if deg0 else "")
        hl_ka = str(loc_pack.get("headline") or localize_role_title_ka(headline_en) or "სპეციალისტი")
        summary_ka = f"{hl_ka}, პრაქტიკული კომპეტენციებით: {top_sk_ka}.{edu_part}" if top_sk_ka else f"{hl_ka}.{edu_part}"

    profile_ka: Dict[str, Any] = {
        "full_name": full_name_ka,
        "headline": str(loc_pack.get("headline") or localize_role_title_ka(headline_en)),
        "summary": summary_ka.strip(),
        "location": location_ka,
        "skills": list(loc_pack.get("skills") or []),
        "work_history": list(loc_pack.get("work_history") or []),
        "education": list(loc_pack.get("education") or []),
        "projects": list(loc_pack.get("projects") or []),
        "languages": langs_ka,
    }
    return profile_ka, generation_mode
