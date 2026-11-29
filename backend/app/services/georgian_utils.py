"""Native Georgian (ka) grammar declension, professional skill/role/degree glossary, and offline localization helpers."""

import re
from typing import Dict, List, Tuple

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
