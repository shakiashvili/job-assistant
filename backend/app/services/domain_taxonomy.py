"""Canonical multi-industry domain taxonomy shared across profile, matcher, query builder, Gemini, and CV services."""

from typing import Any, Dict, List, Tuple

CANONICAL_DOMAIN_ALIASES: Dict[str, str] = {
    "hospitality_reception": "receptionist_hospitality",
    "it_support": "technical_support",
}

DOMAIN_SHORT_CODES: Dict[str, str] = {
    "receptionist_hospitality": "rec",
    "technical_support": "sup",
    "healthcare_hospital": "health",
    "customer_service": "cust",
    "finance_accounting": "fin",
    "marketing_growth": "mkt",
    "logistics_supply_chain": "log",
    "hr_recruiting": "hr",
    "sales_bd": "sales",
    "public_admin_legal": "legal",
    "data_analytics": "data",
    "software_engineering": "swe",
    "qa_tech": "qa",
}


def normalize_domain_key(industry: str) -> str:
    low = (industry or "general_professional").strip().lower()
    return CANONICAL_DOMAIN_ALIASES.get(low, low or "general_professional")


# Ordered specificity rules used to classify a target vacancy title/description into a canonical domain
DOMAIN_DETECTION_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("technical_support", ("technical support", "monitoring", "ტექნიკური მხარდაჭერ", "მხარდაჭერ", "მონიტორინგ", "helpdesk", "service desk", "it support")),
    ("receptionist_hospitality", ("reception", "front desk", "hospitality", "hotel", "რეცეფციონ", "რეგისტრატორ", "მიმღებ", "სასტუმრო")),
    ("healthcare_hospital", ("პაციენტ", "კლინიკ", "საავადმყოფ", "სამედიცინო", "patient", "clinic", "hospital", "medical")),
    ("customer_service", ("ქოლ-ცენტრ", "call center", "მომხმარებელ", "customer support", "customer service", "client service")),
    ("logistics_supply_chain", ("logistics", "supply chain", "procurement", "warehouse", "freight", "ლოჯისტიკ", "შესყიდვ", "საწყობ", "მარაგ", "ტვირთ")),
    ("finance_accounting", ("finance", "accountant", "accounting", "audit", "auditor", "ifrs", "ფინანს", "ბუღალტ", "აუდიტ")),
    ("marketing_growth", ("marketing", "seo", "smm", "growth", "brand", "მარკეტინგ")),
    ("sales_bd", ("sales", "account executive", "business development", "გაყიდვ")),
    ("hr_recruiting", ("recruiter", "human resources", "talent acquisition", "people operations", "hr generalist", "hrbp", "რეკრუტ", "ადამიანური რესურს")),
    ("public_admin_legal", ("legal", "lawyer", "legal counsel", "compliance", "public administration", "იურისტ", "სამართალ", "საჯარო")),
    ("data_analytics", ("data analyst", "business intelligence", "analytics", "ანალიტიკ", "სტატისტიკ", "ეკონომიკ", "კვლევ")),
    ("software_engineering", ("software engineer", "developer", "backend", "frontend", "პროგრამისტ", "დეველოპერ")),
    ("qa_tech", ("qa", "quality assurance", "tester", "test engineer", "sdet", "ტესტ", "ხარისხის უზრუნველყოფ", "ავტომატიზ")),
)


def detect_domain_from_text(text: str, fallback_industry: str = "general_professional") -> str:
    """Detects the canonical industry key from vacancy text, falling back to the normalized profile industry."""
    low = (text or "").lower()
    for domain_key, keywords in DOMAIN_DETECTION_RULES:
        if any(kw in low for kw in keywords):
            return domain_key
    return normalize_domain_key(fallback_industry)


def detect_domain_short_code(text: str, industry: str = "general_professional") -> str:
    """Returns compact domain code ('qa', 'swe', 'fin', ..., 'other') for narrative generation."""
    norm = normalize_domain_key(industry)
    if norm in DOMAIN_SHORT_CODES:
        # Prefer explicit vacancy text domain if text clearly specifies a different role (e.g., Support vs QA)
        detected = detect_domain_from_text(text, fallback_industry=norm)
        return DOMAIN_SHORT_CODES.get(detected, DOMAIN_SHORT_CODES[norm])
    detected = detect_domain_from_text(text, fallback_industry=norm)
    return DOMAIN_SHORT_CODES.get(detected, "other")


# Profile detection catalog (used by profile_service.py)
DOMAIN_PROFILE_CATALOG: List[Dict[str, Any]] = [
    {
        "target_industry": "logistics_supply_chain",
        "detected_industry": "Supply Chain & Logistics",
        "primary_role": "Logistics & Supply Chain Specialist",
        "adjacent_roles": ["Procurement Specialist", "Dispatch & Freight Operations", "Inventory & Warehouse Analyst", "Operations Coordinator"],
        "signals": ["logistics", "supply chain", "procurement", "warehouse", "freight", "dispatch", "customs", "incoterms", "inventory", "vendor management", "operations manager", "ლოჯისტიკ", "შესყიდვ", "მომარაგებ"],
    },
    {
        "target_industry": "finance_accounting",
        "detected_industry": "Finance & Accounting",
        "primary_role": "Financial Analyst & Accountant",
        "adjacent_roles": ["Audit Associate", "Billing & Reconciliation Specialist", "Operations & Reporting Analyst", "Treasury Coordinator"],
        "signals": ["accounting", "accountant", "financial analyst", "bookkeeping", "ifrs", "gaap", "tax", "payroll", "1c accounting", "oris", "quickbooks", "financial reporting", "treasury", "controller", "rs.ge", "ბუღალტ", "ფინანს", "აუდიტ"],
    },
    {
        "target_industry": "data_analytics",
        "detected_industry": "Data & Business Analytics",
        "primary_role": "Data & BI Analyst",
        "adjacent_roles": ["Data Quality Engineer", "Operations Reporting Specialist", "SQL Data Analyst", "Business Analyst"],
        "signals": ["data analyst", "power bi", "tableau", "looker", "etl", "data quality", "bi developer", "business analyst", "ანალიტიკოს"],
    },
    {
        "target_industry": "marketing_growth",
        "detected_industry": "Marketing & Digital Growth",
        "primary_role": "Digital Marketing Specialist",
        "adjacent_roles": ["SMM & Content Coordinator", "Performance Marketing Associate", "E-Commerce Coordinator", "Brand & PR Specialist"],
        "signals": ["digital marketing", "marketing manager", "seo", "smm", "meta ads", "google ads", "copywriter", "content manager", "brand", "hubspot", "social media", "მარკეტინგ"],
    },
    {
        "target_industry": "sales_bd",
        "detected_industry": "Sales & Business Development",
        "primary_role": "B2B Sales & Account Specialist",
        "adjacent_roles": ["Client Onboarding Specialist", "Customer Success Associate", "CRM & Lead Operations Specialist", "Business Support Coordinator"],
        "signals": ["sales manager", "business development", "b2b sales", "account executive", "account manager", "lead generation", "pipeline", "negotiation", "გაყიდვ"],
    },
    {
        "target_industry": "hr_recruiting",
        "detected_industry": "HR & Talent Acquisition",
        "primary_role": "HR & Talent Acquisition Specialist",
        "adjacent_roles": ["People Operations Coordinator", "Office & Admin Coordinator", "Onboarding Specialist", "Training Coordinator"],
        "signals": ["recruiter", "human resources", "talent acquisition", "hr generalist", "hrbp", "people operations", "hris", "onboarding", "compensation", "ადამიანური რესურს", "რეკრუტ"],
    },
    {
        "target_industry": "public_admin_legal",
        "detected_industry": "Public Administration & Legal",
        "primary_role": "Legal & Public Policy Specialist",
        "adjacent_roles": ["Compliance & Audit Coordinator", "Public Procurement Officer", "Administrative Department Specialist", "Contract Specialist"],
        "signals": ["public administration", "lawyer", "legal counsel", "compliance", "procurement law", "contract law", "იურისტ", "საჯარო მმართველ"],
    },
    {
        "target_industry": "receptionist_hospitality",
        "detected_industry": "Hospitality & Front Office",
        "primary_role": "Front Desk Receptionist & Hospitality Specialist",
        "adjacent_roles": ["Guest Relations Coordinator", "Hotel Reservations Agent", "Office Administrator", "Customer Service Specialist"],
        "signals": ["receptionist", "hotel", "opera pms", "fidelio", "hospitality", "guest relations", "მიმღები"],
    },
    {
        "target_industry": "healthcare_hospital",
        "detected_industry": "Healthcare & Medical Admin",
        "primary_role": "Hospital Patient Coordinator & Medical Receptionist",
        "adjacent_roles": ["Clinic Administrator", "Medical Insurance Coordinator", "Front Desk Coordinator", "Patient Support Specialist"],
        "signals": ["patient coordinator", "medical receptionist", "hospital", "clinic", "ehr", "emr", "სამედიცინო"],
    },
    {
        "target_industry": "technical_support",
        "detected_industry": "IT Support & Technical Operations",
        "primary_role": "IT Support Engineer / Helpdesk Specialist",
        "adjacent_roles": ["System Administrator (Junior)", "Service Desk & Monitoring Specialist", "Application Support Engineer", "Network & Desktop Support"],
        "signals": ["it support", "technical support", "helpdesk", "service desk", "sysadmin", "system administrator", "active directory", "windows server", "office 365", "microsoft 365", "intune", "tcp/ip", "vpn", "desktop support", "l1 support", "l2 support", "it specialist", "noc", "ტექნიკური მხარდაჭერ", "სისტემური ადმინისტრატორ", "აიტი სპეციალისტ", "ჰელპდესკ"],
    },
    {
        "target_industry": "customer_service",
        "detected_industry": "Customer Support & Client Success",
        "primary_role": "Customer Service & Client Care Specialist",
        "adjacent_roles": ["Technical Support Specialist L1/L2", "Client Onboarding Coordinator", "Manual QA / Support Specialist", "Operations Assistant"],
        "signals": ["customer service", "client care", "zendesk", "intercom", "omnichannel support", "მომხმარებელთა მხარდაჭერა"],
    },
    {
        "target_industry": "software_engineering",
        "detected_industry": "Software Engineering & Backend",
        "primary_role": "Junior Software / Python Engineer",
        "adjacent_roles": ["QA Automation Engineer (SDET)", "Technical Support Engineer L2/L3", "Data & ETL Engineer", "DevOps / Junior Cloud Engineer"],
        "signals": ["backend developer", "frontend developer", "full stack", "fastapi", "django", "react developer", "პროგრამისტი", "დეველოპერი"],
    },
    {
        "target_industry": "qa_tech",
        "detected_industry": "IT & Software QA",
        "primary_role": "QA Automation & Software Test Engineer",
        "adjacent_roles": ["Technical Support Engineer L2/L3", "Data Quality Analyst", "Junior Python / Automation Developer", "IT Operations Specialist"],
        "signals": ["qa", "quality assurance", "tester", "playwright", "selenium", "cypress", "pytest", "sdet", "ტესტ"],
    },
]

# Direct domain signals (used by matcher_service.py)
DEFAULT_DOMAIN_SIGNALS: Dict[str, List[str]] = {
    "qa_tech": ["qa", "quality assurance", "quality engineer", "test engineer", "software test", "manual test", "tester", "sdet", "qa automation", "test automation", "ტესტერ", "ტესტირებ", "ხარისხის უზრუნველყოფ"],
    "software_engineering": ["developer", "software engineer", "backend", "frontend", "full stack", "python engineer", "devops", "პროგრამისტი", "დეველოპერი"],
    "data_analytics": ["data analyst", "business intelligence", "bi analyst", "analytics", "power bi", "tableau", "ანალიტიკოს"],
    "finance_accounting": ["accountant", "accounting", "finance", "financial", "audit", "tax", "payroll", "ifrs", "treasury", "controller", "ბუღალტ", "ფინანს", "აუდიტ"],
    "hr_recruiting": ["hr", "human resources", "recruiter", "talent acquisition", "people operations", "onboarding", "hrbp", "ადამიანური რესურს", "რეკრუტ"],
    "marketing_growth": ["marketing", "seo", "smm", "content", "brand", "growth", "performance marketing", "copywriter", "მარკეტინგ"],
    "sales_bd": ["sales", "account executive", "account manager", "business development", "b2b", "გაყიდვ"],
    "logistics_supply_chain": ["logistics", "supply chain", "procurement", "warehouse", "freight", "dispatch", "inventory", "ლოჯისტიკ", "შესყიდვ", "მომარაგებ"],
    "public_admin_legal": ["legal", "lawyer", "counsel", "compliance", "public policy", "procurement", "იურისტ", "საჯარო"],
    "receptionist_hospitality": ["reception", "front desk", "hospitality", "concierge", "hotel", "guest", "მიმღებ", "რეცეფც", "სასტუმრ", "ადმინისტრატორ"],
    "healthcare_hospital": ["medical", "hospital", "clinic", "patient", "nurse", "pharmacy", "სამედიცინო", "კლინიკ", "პაციენტ", "ექთანი", "რეგისტრატორ"],
    "technical_support": ["it support", "technical support", "helpdesk", "service desk", "sysadmin", "system administrator", "network administrator", "desktop support", "it specialist", "active directory", "noc", "l1", "l2", "ტექნიკური მხარდაჭერ", "სისტემური ადმინისტრატორ", "აიტი სპეციალისტ", "ჰელპდესკ"],
    "customer_service": ["support", "customer", "client", "call center", "helpdesk", "მხარდაჭერ", "ოპერატორ", "ქოლ"],
}

# Portal query templates (used by query_builder.py)
DOMAIN_QUERY_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "qa_tech": {
        "primary_ge": ["QA", "Tester", "ხარისხის უზრუნველყოფა"],
        "adjacent_ge": ["SQL", "Python"],
        "remote_int": ["QA", "Tester", "Automation"],
        "is_it_category": True,
        "jobs_ge_cid": 6,
        "djinni_kw": "QA",
        "dou_cat": "QA",
        "justjoin_cat": "testing",
        "domain_kw": ["qa", "quality assurance", "tester", "test engineer", "sdet", "automation", "playwright", "cypress", "selenium", "ტესტ", "ხარისხის უზრუნველყოფ"],
        "adjacent_kw": ["data quality", "sql", "python", "integration engineer", "application support", "automation developer", "devops", "ანალიტიკ"],
    },
    "software_engineering": {
        "primary_ge": ["Developer", "პროგრამისტი"],
        "adjacent_ge": ["Backend", "Support"],
        "remote_int": ["Python", "Developer", "JavaScript"],
        "is_it_category": True,
        "jobs_ge_cid": 6,
        "djinni_kw": "Python",
        "dou_cat": "Python",
        "justjoin_cat": "python",
        "domain_kw": ["developer", "engineer", "programmer", "backend", "frontend", "full stack", "python", "typescript", "დეველოპერ", "პროგრამისტ"],
        "adjacent_kw": ["devops", "technical support", "sql", "data", "automation", "მხარდაჭერ"],
    },
    "data_analytics": {
        "primary_ge": ["Analyst", "SQL"],
        "adjacent_ge": ["BI", "Operations"],
        "remote_int": ["Data Analyst", "BI"],
        "is_it_category": True,
        "jobs_ge_cid": 6,
        "djinni_kw": "Data Analyst",
        "dou_cat": "Analyst",
        "justjoin_cat": "data",
        "domain_kw": ["analyst", "data", "power bi", "tableau", "sql", "reporting", "ანალიტიკოს"],
        "adjacent_kw": ["finance", "operations", "excel", "python", "reporting", "ფინანს"],
    },
    "logistics_supply_chain": {
        "primary_ge": ["ლოჯისტიკა", "Logistics"],
        "adjacent_ge": ["შესყიდვები", "Operations"],
        "remote_int": ["Logistics", "Supply Chain"],
        "is_it_category": False,
        "jobs_ge_cid": 5,
        "djinni_kw": "kw:Logistics",
        "dou_cat": None,
        "justjoin_cat": None,
        "domain_kw": ["logistics", "supply chain", "procurement", "warehouse", "dispatch", "freight", "customs", "ლოჯისტიკ", "შესყიდვ", "საწყობ", "მომარაგებ"],
        "adjacent_kw": ["operations", "import", "export", "inventory", "coordinator", "ოპერაციებ", "კოორდინატორ", "ადმინისტრატორ"],
    },
    "finance_accounting": {
        "primary_ge": ["ბუღალტერი", "Finance"],
        "adjacent_ge": ["Audit", "Financial Analyst"],
        "remote_int": ["Finance", "Accounting", "Financial Analyst"],
        "is_it_category": False,
        "jobs_ge_cid": 3,
        "djinni_kw": "kw:Finance",
        "dou_cat": "Finance",
        "justjoin_cat": "analytics",
        "domain_kw": ["finance", "accountant", "accounting", "audit", "bookkeeper", "ifrs", "1c", "oris", "financial analyst", "ბუღალტ", "ფინანს", "აუდიტ"],
        "adjacent_kw": ["analyst", "billing", "treasury", "controller", "excel", "fp&a", "ანალიტიკ"],
    },
    "marketing_growth": {
        "primary_ge": ["მარკეტინგი", "Marketing"],
        "adjacent_ge": ["Content", "SMM"],
        "remote_int": ["Marketing", "SEO", "Growth"],
        "is_it_category": False,
        "jobs_ge_cid": 4,
        "djinni_kw": "Marketing",
        "dou_cat": "Marketing",
        "justjoin_cat": None,
        "domain_kw": ["marketing", "seo", "smm", "social media", "copywriter", "ads", "brand", "growth", "მარკეტინგ", "კონტენტ"],
        "adjacent_kw": ["pr", "communications", "e-commerce", "digital", "კომუნიკაცი"],
    },
    "sales_bd": {
        "primary_ge": ["გაყიდვები", "Sales"],
        "adjacent_ge": ["Account Manager", "Business Development"],
        "remote_int": ["Sales", "Business Development"],
        "is_it_category": False,
        "jobs_ge_cid": 2,
        "djinni_kw": "Sales",
        "dou_cat": "Sales",
        "justjoin_cat": None,
        "domain_kw": ["sales", "business development", "account manager", "account executive", "b2b", "გაყიდვ", "კონსულტანტ"],
        "adjacent_kw": ["customer", "crm", "onboarding", "partnerships", "მომხმარებელ"],
    },
    "hr_recruiting": {
        "primary_ge": ["HR", "ადამიანური რესურსები"],
        "adjacent_ge": ["Recruiter", "People Operations"],
        "remote_int": ["HR", "Recruiter", "Talent Acquisition"],
        "is_it_category": False,
        "jobs_ge_cid": 1,
        "djinni_kw": "HR",
        "dou_cat": "HR",
        "justjoin_cat": None,
        "domain_kw": ["hr", "recruiter", "talent acquisition", "human resources", "people operations", "onboarding", "ადამიანური რესურს", "რეკრუტ"],
        "adjacent_kw": ["office manager", "coordinator", "administrative", "ადმინისტრ"],
    },
    "public_admin_legal": {
        "primary_ge": ["იურისტი", "Legal"],
        "adjacent_ge": ["Compliance", "ადმინისტრაციული"],
        "remote_int": ["Legal", "Compliance"],
        "is_it_category": False,
        "jobs_ge_cid": 7,
        "djinni_kw": "kw:Legal",
        "dou_cat": "Legal",
        "justjoin_cat": None,
        "domain_kw": ["legal", "lawyer", "counsel", "compliance", "policy", "public administration", "იურისტ", "სამართლ", "შესყიდვ", "ადმინისტრაცი"],
        "adjacent_kw": ["coordinator", "specialist", "clerk", "analyst", "სტაჟიორი", "სპეციალისტ"],
    },
    "receptionist_hospitality": {
        "primary_ge": ["Receptionist", "მიმღები"],
        "adjacent_ge": ["ადმინისტრატორი", "Hospitality"],
        "remote_int": ["Hospitality", "Guest"],
        "is_it_category": False,
        "jobs_ge_cid": 10,
        "djinni_kw": None,
        "dou_cat": None,
        "justjoin_cat": None,
        "domain_kw": ["receptionist", "front desk", "hospitality", "concierge", "hotel", "guest", "მიმღები", "რეცეფციონისტი", "სასტუმრო", "ადმინისტრატორი"],
        "adjacent_kw": ["customer service", "office manager", "coordinator", "მომხმარებელ"],
    },
    "healthcare_hospital": {
        "primary_ge": ["სამედიცინო", "Medical"],
        "adjacent_ge": ["კლინიკა", "Nurse"],
        "remote_int": ["Healthcare", "Clinical", "Medical"],
        "is_it_category": False,
        "jobs_ge_cid": 8,
        "djinni_kw": None,
        "dou_cat": None,
        "justjoin_cat": None,
        "domain_kw": ["medical", "hospital", "clinic", "patient", "clinical", "nurse", "pharmacy", "სამედიცინო", "კლინიკა", "პაციენტ", "ექთანი", "რეგისტრატორი"],
        "adjacent_kw": ["reception", "coordinator", "administrator", "ადმინისტრატორი"],
    },
    "technical_support": {
        "primary_ge": ["IT Support", "ტექნიკური მხარდაჭერა", "Helpdesk"],
        "adjacent_ge": ["SysAdmin", "სისტემური ადმინისტრატორი"],
        "remote_int": ["IT Support", "Technical Support", "Service Desk"],
        "is_it_category": True,
        "jobs_ge_cid": 6,
        "djinni_kw": "Support",
        "dou_cat": "Support",
        "justjoin_cat": "support",
        "domain_kw": ["it support", "technical support", "helpdesk", "service desk", "sysadmin", "system administrator", "network", "active directory", "linux", "windows server", "tcp/ip", "vpn", "desktop support", "it specialist", "ტექნიკური მხარდაჭერ", "სისტემური ადმინისტრატორ", "აიტი სპეციალისტ", "ჰელპდესკ"],
        "adjacent_kw": ["application support", "monitoring", "noc", "devops", "sql", "jira", "customer support", "მონიტორინგ"],
    },
    "customer_service": {
        "primary_ge": ["Support", "მხარდაჭერა"],
        "adjacent_ge": ["Customer", "Operator"],
        "remote_int": ["Customer Support", "Support"],
        "is_it_category": False,
        "jobs_ge_cid": 1,
        "djinni_kw": "Support",
        "dou_cat": "Support",
        "justjoin_cat": "support",
        "domain_kw": ["support", "customer service", "client care", "call center", "helpdesk", "მხარდაჭერა", "ოპერატორი", "ქოლ"],
        "adjacent_kw": ["onboarding", "coordinator", "client success", "ადმინისტრატორი"],
    },
}

# Bilingual narrative focus tuples (KA, EN) per canonical domain
DOMAIN_LETTER_FOCUS: Dict[str, Tuple[Tuple[str, str, str], Tuple[str, str, str]]] = {
    "technical_support": (
        ("ტექნიკური მხარდაჭერისა და მონიტორინგის მიმართულებით", "ინციდენტების დიაგნოსტიკას (SQL, Jira, API) და მოთხოვნების სწრაფ მოგვარებას", "სისტემების სტაბილურ მუშაობასა და ტექნიკურ მხარდაჭერაში"),
        ("technical support, systems monitoring, and incident triage", "diagnosing system logs, validating API/SQL flows, and resolving escalations within SLA", "support responsiveness and system reliability"),
    ),
    "receptionist_hospitality": (
        ("სტუმარმასპინძლობის და Front Desk ოპერაციების სფეროში", "სტუმრების მიღებას, ჯავშნების კოორდინაციას და პროფესიონალურ კომუნიკაციას", "სერვისის ხარისხისა და სტუმრების კმაყოფილების ზრდაში"),
        ("front office operations and guest relations", "delivering seamless check-ins, reservation coordination, and multilingual hospitality", "guest satisfaction and smooth front-desk operations"),
    ),
    "healthcare_hospital": (
        ("პაციენტთა კოორდინაციისა და სამედიცინო ადმინისტრირების მიმართულებით", "პაციენტების მიღებას, სადაზღვევო პროცესებისა და განრიგის ზუსტ მართვას", "კლინიკის ადმინისტრაციული პროცესების გამართულობაში"),
        ("patient coordination and clinical administration", "managing patient intake, scheduling, and insurance authorizations accurately", "patient service quality and smooth clinic workflows"),
    ),
    "customer_service": (
        ("მომხმარებელთა მომსახურებისა და კომუნიკაციის მიმართულებით", "მომართვების სწრაფ გადაჭრას და CRM სისტემების ეფექტურ მართვას", "მომხმარებელთა გამოცდილების გაუმჯობესებაში"),
        ("customer support and client operations", "resolving escalations cleanly across chat, phone, and CRM channels", "support responsiveness and client retention"),
    ),
    "logistics_supply_chain": (
        ("ლოჯისტიკისა და მიწოდების ჯაჭვის კოორდინაციის მიმართულებით", "ტვირთების კოორდინაციას, მარაგებისა და დოკუმენტაციის კონტროლს", "ლოჯისტიკური ოპერაციების სისწრაფესა და სიზუსტეში"),
        ("logistics, procurement, and supply chain operations", "coordinating shipments, supplier schedules, inventory tracking, and customs docs", "supply chain efficiency and on-time delivery"),
    ),
    "finance_accounting": (
        ("ფინანსების, ბუღალტერიისა და ანალიტიკის მიმართულებით", "ფინანსურ აღრიცხვას, რეპორტინგის მომზადებასა და მონაცემების კონტროლს", "ფინანსური პროცესების სიზუსტეში"),
        ("finance, accounting, and analytical reporting", "maintaining accurate financial reconciliations, reporting, and compliance controls", "financial accuracy and operational clarity"),
    ),
    "marketing_growth": (
        ("მარკეტინგისა და ციფრული კამპანიების მიმართულებით", "კამპანიების დაგეგმვას, კონტენტის მართვასა და შედეგების ანალიტიკას", "მარკეტინგული მიზნების მიღწევაში"),
        ("digital marketing and campaign growth", "planning acquisition campaigns, content workflows, and conversion analytics", "brand reach and measurable growth"),
    ),
    "sales_bd": (
        ("გაყიდვებისა და ბიზნესის განვითარების მიმართულებით", "პარტნიორებთან ურთიერთობების მართვასა და მოლაპარაკებების წარმოებას", "გაყიდვებისა და კლიენტთა ბაზის ზრდაში"),
        ("B2B sales and account management", "building client pipelines, managing onboarding, and hitting revenue targets", "client acquisition and revenue execution"),
    ),
    "hr_recruiting": (
        ("ადამიანური რესურსებისა და რეკრუტინგის მიმართულებით", "შერჩევის პროცესების წარმართვასა და ონბორდინგის კოორდინაციას", "ძლიერი გუნდის ჩამოყალიბებაში"),
        ("human resources, talent acquisition, and people operations", "managing hiring pipelines, onboarding, and structured HR policies", "hiring quality and team retention"),
    ),
    "public_admin_legal": (
        ("სამართლებრივი მხარდაჭერისა და საჯარო ადმინისტრირების მიმართულებით", "ხელშეკრულებების ანალიზს, შესაბამისობის კონტროლსა და დოკუმენტაციის წარმოებას", "სამართლებრივ სიზუსტეში"),
        ("legal analysis, compliance, and public administration", "reviewing contracts, ensuring regulatory alignment, and maintaining legal documentation", "compliance accuracy and institutional governance"),
    ),
    "data_analytics": (
        ("მონაცემთა ანალიტიკისა და BI რეპორტინგის მიმართულებით", "SQL მოთხოვნების, დეშბორდებისა და ანალიტიკური რეპორტების მომზადებას", "მონაცემებზე დაფუძნებული გადაწყვეტილებების სიზუსტეში"),
        ("data and business intelligence analytics", "building SQL queries, dashboards, and executive reporting", "data accuracy and analytical clarity"),
    ),
    "software_engineering": (
        ("პროგრამული უზრუნველყოფის ინჟინერიის მიმართულებით", "საიმედო backend და web სერვისების შექმნასა და ტესტირებას", "სისტემების სტაბილურ განვითარებაში"),
        ("software engineering and web service development", "building maintainable backend and web services with clean test coverage", "reliable product delivery"),
    ),
    "qa_tech": (
        ("QA ავტომატიზაციასა და API/Manual ტესტირებაში", "რეგრესიული ტესტების შექმნას, REST API შემოწმებასა და ხარვეზების ადრეულ აღმოჩენას", "პროდუქტის ხარისხის სტაბილურობაში"),
        ("QA automation and manual/API test engineering", "automating regression coverage, validating REST APIs, and catching defects before release", "release confidence and test stability"),
    ),
}
