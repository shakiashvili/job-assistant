"""Canonical multi-industry domain taxonomy shared across profile, matcher, query builder, Gemini, and CV services."""

from typing import Any, Dict, List, Tuple

CANONICAL_DOMAIN_ALIASES: Dict[str, str] = {
    "hospitality_reception": "receptionist_hospitality",
    "hospitality_travel": "receptionist_hospitality",
    "it_support": "technical_support",
    "legal_compliance": "public_admin_legal",
    "healthcare_medical": "healthcare_hospital",
}

# Single canonical QA/testing-only skill noise set shared by cv_generator_service, cv_pivot_adapter,
# gemini_service, and matcher_service when pivoting AWAY from QA/Software Testing into other sectors.
QA_TECH_NOISE_SKILLS: frozenset[str] = frozenset({
    "playwright", "selenium", "cypress", "pytest", "vividus", "pom", "allure",
    "testrail", "xray", "stlc", "smoke", "uat", "uat & retesting", "retesting",
    "test evidence & retesting", "decision tables", "test plans", "test cases",
    "regression testing", "regression", "manual testing", "qa automation", "appium",
    "junit", "testng", "webdriver", "k6", "jmeter", "bdd", "cd", "ci/cd",
    "github actions", "gitlab ci", "docker", "fastapi", "typescript", "postman",
    "rest api", "api testing", "json response validation", "chrome devtools", "qa",
})

DOMAIN_SHORT_CODES: Dict[str, str] = {
    "receptionist_hospitality": "rec",
    "technical_support": "sup",
    "healthcare_hospital": "health",
    "customer_service": "cust",
    "finance_accounting": "fin",
    "banking_insurance": "bank",
    "marketing_growth": "mkt",
    "media_design": "media",
    "logistics_supply_chain": "log",
    "hr_recruiting": "hr",
    "sales_bd": "sales",
    "public_admin_legal": "legal",
    "data_analytics": "data",
    "software_engineering": "swe",
    "qa_tech": "qa",
    "education_teaching": "edu",
    "engineering_construction": "eng",
    "agriculture_food": "agri",
    "pharmacy_biotech": "pharm",
    "aviation_tourism": "tour",
}


def normalize_domain_key(industry: str) -> str:
    low = (industry or "general_professional").strip().lower()
    if not low or low == "general_professional":
        return "general_professional"
    if low in CANONICAL_DOMAIN_ALIASES:
        return CANONICAL_DOMAIN_ALIASES[low]
    if low in DOMAIN_SHORT_CODES:
        return low
    # Normalize human-readable AI industry strings (e.g. "Customer Support & Operations" -> "customer_service")
    if "customer" in low or "client care" in low or "call center" in low or "მომხმარებელ" in low:
        return "customer_service"
    for domain_key, keywords in DOMAIN_DETECTION_RULES:
        if any(kw in low for kw in keywords):
            return domain_key
    return low


# Ordered specificity rules used to classify a target vacancy title/description into a canonical domain
DOMAIN_DETECTION_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("technical_support", ("technical support", "monitoring", "ტექნიკური მხარდაჭერ", "მხარდაჭერ", "მონიტორინგ", "helpdesk", "service desk", "it support")),
    ("receptionist_hospitality", ("reception", "front desk", "hospitality", "hotel", "რეცეფციონ", "რეგისტრატორ", "მიმღებ", "სასტუმრო")),
    ("healthcare_hospital", ("პაციენტ", "კლინიკ", "საავადმყოფ", "სამედიცინო", "რეაბილიტაცი", "ფიზიკური მედიცინ", "ფიზიოთერაპ", "patient", "clinic", "hospital", "medical", "rehabilitation", "physiotherapy")),
    ("pharmacy_biotech", ("pharmacy", "pharmacist", "biotech", "laboratory", "pharma", "ფარმაც", "აფთიაქ", "ბიოტექ", "ლაბორატორი")),
    ("education_teaching", ("teacher", "lecturer", "tutor", "educator", "curriculum", "pedagogy", "მასწავლებ", "ლექტორ", "პედაგოგ", "ტუტორ", "რეპეტიტორ")),
    ("engineering_construction", ("civil engineer", "architect", "autocad", "revit", "construction", "structural", "mep", "ინჟინერ", "არქიტექტ", "მშენებლ", "კონსტრუქტ")),
    ("agriculture_food", ("agronomist", "agriculture", "food safety", "haccp", "viticulture", "winemaking", "აგრონომ", "სოფლის მეურნ", "სურსათ", "მევენახ", "მეღვინ")),
    ("aviation_tourism", ("aviation", "flight attendant", "travel agent", "tour operator", "tourism", "airline", "ავიაცი", "ტურიზმ", "ტუროპერატორ", "გიდ", "ავიაკომპანი")),
    ("media_design", ("graphic design", "ui/ux", "figma", "adobe", "video editor", "journalist", "illustrator", "დიზაინ", "ჟურნალისტ", "მედია", "მონტაჟ", "ფოტოგრაფ")),
    ("banking_insurance", ("credit officer", "loan officer", "underwriter", "insurance", "bank teller", "banking", "საკრედიტ", "დაზღვევ", "საბანკ", "მოლარე-ოპერატორ", "ანდერაიტ")),
    ("customer_service", ("ქოლ-ცენტრ", "call center", "მომხმარებელ", "customer support", "customer service", "client service")),
    ("logistics_supply_chain", ("logistics", "supply chain", "procurement", "warehouse", "freight", "ლოჯისტიკ", "შესყიდვ", "საწყობ", "მარაგ", "ტვირთ")),
    ("finance_accounting", ("finance", "accountant", "accounting", "audit", "auditor", "ifrs", "ფინანს", "ბუღალტ", "აუდიტ")),
    ("marketing_growth", ("marketing", "seo", "smm", "growth", "brand", "მარკეტინგ")),
    ("sales_bd", ("sales", "account executive", "business development", "real estate", "realtor", "broker", "telesales", "გაყიდვ", "უძრავი ქონებ", "ბროკერ", "სამედიცინო წარმომადგენელ")),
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
        "detected_industry": "Sales, Real Estate & Business Development",
        "primary_role": "Sales & Real Estate Specialist",
        "adjacent_roles": ["Real Estate Agent / Broker", "Medical / Pharma Representative", "Account Manager & Client Relations", "CRM & Telesales Specialist"],
        "signals": [
            "sales manager", "business development", "b2b sales", "b2c sales", "account executive", "account manager",
            "lead generation", "pipeline", "negotiation", "telesales", "real estate", "realtor", "broker",
            "გაყიდვ", "უძრავი ქონებ", "ბროკერ", "სატელეფონო გაყიდვ", "კლიენტებთან ურთიერთობ", "სამედიცინო წარმომადგენელ",
        ],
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
        "detected_industry": "Healthcare, Rehabilitation & Medical Admin",
        "primary_role": "Healthcare & Rehabilitation Specialist",
        "adjacent_roles": ["Medical Representative", "Clinic Administrator", "Rehabilitation Intern / Assistant", "Patient Support Specialist"],
        "signals": ["patient coordinator", "medical receptionist", "hospital", "clinic", "ehr", "emr", "rehabilitation", "physical medicine", "physiotherapy", "სამედიცინო", "რეაბილიტაცი", "ფიზიკური მედიცინ", "ფიზიოთერაპ", "თსსუ"],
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
        "adjacent_roles": ["Technical Support Specialist L1/L2", "Client Onboarding Coordinator", "Client Experience / Service Quality Specialist", "Operations Assistant"],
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
    {
        "target_industry": "education_teaching",
        "detected_industry": "Education & Teaching",
        "primary_role": "Educator & Academic Instructor",
        "adjacent_roles": ["Academic Coordinator", "Training & L&D Specialist", "Curriculum Developer", "Tutor / Mentor"],
        "signals": ["teacher", "lecturer", "tutor", "pedagogy", "curriculum", "teaching", "მასწავლებ", "ლექტორ", "პედაგოგ", "ტუტორ", "რეპეტიტორ"],
    },
    {
        "target_industry": "engineering_construction",
        "detected_industry": "Engineering, Architecture & Construction",
        "primary_role": "Civil / Structural Engineer & Architect",
        "adjacent_roles": ["BIM / CAD Specialist", "Site Supervision Engineer", "Project Quantity Surveyor", "MEP Coordinator"],
        "signals": ["civil engineer", "architect", "autocad", "revit", "bim", "construction", "structural", "mep", "ინჟინერ", "არქიტექტ", "მშენებლ"],
    },
    {
        "target_industry": "agriculture_food",
        "detected_industry": "Agriculture & Food Technology",
        "primary_role": "Agronomist & Food Safety Specialist",
        "adjacent_roles": ["Quality Control Technologist (HACCP)", "Viticulture / Winemaking Specialist", "Agribusiness Coordinator"],
        "signals": ["agronomist", "agriculture", "haccp", "iso 22000", "food safety", "viticulture", "winemaking", "აგრონომ", "სოფლის მეურნ", "სურსათ", "მეღვინ"],
    },
    {
        "target_industry": "banking_insurance",
        "detected_industry": "Banking, Credit & Insurance",
        "primary_role": "Banking & Insurance Specialist",
        "adjacent_roles": ["Credit / Loan Officer", "Insurance Underwriter", "Claims Specialist", "Branch Operations Specialist"],
        "signals": ["credit officer", "loan officer", "underwriter", "insurance", "bank teller", "retail banking", "claims", "საკრედიტ", "დაზღვევ", "საბანკ", "მოლარე"],
    },
    {
        "target_industry": "media_design",
        "detected_industry": "Media, Creative & Design",
        "primary_role": "Graphic / UI-UX Designer & Media Specialist",
        "adjacent_roles": ["Visual Content Creator", "Video Editor / Motion Designer", "Journalist / PR Editor", "Brand Designer"],
        "signals": ["graphic design", "ui/ux", "figma", "photoshop", "illustrator", "after effects", "premiere", "journalist", "დიზაინ", "ჟურნალისტ", "მედია"],
    },
    {
        "target_industry": "pharmacy_biotech",
        "detected_industry": "Pharmacy, Biotech & Laboratory",
        "primary_role": "Pharmacist & Biotech Lab Specialist",
        "adjacent_roles": ["Medical Representative", "Clinical Research Associate", "Quality Control Chemist", "Regulatory Affairs Specialist"],
        "signals": ["pharmacist", "pharmacy", "biotech", "pharmacology", "gmp", "laboratory", "clinical trial", "ფარმაც", "აფთიაქ", "ბიოტექ", "ლაბორატორი"],
    },
    {
        "target_industry": "aviation_tourism",
        "detected_industry": "Aviation, Travel & Tourism",
        "primary_role": "Tourism & Aviation Operations Specialist",
        "adjacent_roles": ["Travel Consultant / Tour Operator", "Airline Passenger Service Agent", "Flight Coordinator", "Hospitality Tour Guide"],
        "signals": ["aviation", "airline", "flight attendant", "tour operator", "travel agent", "tourism", "amadeus", "sabre", "ავიაცი", "ტურიზმ", "ტუროპერატორ", "გიდ"],
    },
]

# Direct domain signals (used by matcher_service.py)
DEFAULT_DOMAIN_SIGNALS: Dict[str, List[str]] = {
    "qa_tech": ["qa", "quality assurance", "quality engineer", "test engineer", "software test", "manual test", "tester", "sdet", "qa automation", "test automation", "ტესტერ", "ტესტირებ", "ხარისხის უზრუნველყოფ"],
    "software_engineering": ["developer", "software engineer", "backend", "frontend", "full stack", "python engineer", "devops", "პროგრამისტი", "დეველოპერი"],
    "data_analytics": ["data analyst", "business intelligence", "bi analyst", "analytics", "power bi", "tableau", "ანალიტიკოს", "ანალიტიკ"],
    "finance_accounting": ["accountant", "accounting", "finance", "financial", "audit", "tax", "payroll", "ifrs", "treasury", "controller", "risk", "banking", "credit", "ბუღალტ", "ფინანს", "აუდიტ", "ეკონომიკ"],
    "banking_insurance": ["credit officer", "loan officer", "underwriter", "insurance", "banking", "teller", "claims", "საკრედიტ", "დაზღვევ", "საბანკ", "მოლარე"],
    "hr_recruiting": ["hr", "human resources", "recruiter", "talent acquisition", "people operations", "onboarding", "hrbp", "ადამიანური რესურს", "რეკრუტ"],
    "marketing_growth": ["marketing", "seo", "smm", "content", "brand", "growth", "performance marketing", "copywriter", "მარკეტინგ"],
    "media_design": ["graphic design", "ui/ux", "figma", "photoshop", "illustrator", "video editor", "journalist", "დიზაინ", "ჟურნალისტ", "მედია"],
    "sales_bd": ["sales", "account executive", "account manager", "business development", "b2b", "b2c", "real estate", "realtor", "broker", "telesales", "გაყიდვ", "უძრავი ქონებ", "ბროკერ", "სამედიცინო წარმომადგენელ"],
    "logistics_supply_chain": ["logistics", "supply chain", "procurement", "warehouse", "freight", "dispatch", "inventory", "ლოჯისტიკ", "შესყიდვ", "მომარაგებ"],
    "public_admin_legal": ["legal", "lawyer", "counsel", "compliance", "public policy", "procurement", "იურისტ", "საჯარო", "სამართალ", "სამართლებრივ"],
    "receptionist_hospitality": ["reception", "front desk", "hospitality", "concierge", "hotel", "guest", "მიმღებ", "რეცეფც", "სასტუმრ", "ადმინისტრატორ"],
    "healthcare_hospital": ["medical", "hospital", "clinic", "patient", "nurse", "pharmacy", "rehabilitation", "physical medicine", "physiotherapy", "სამედიცინო", "კლინიკ", "პაციენტ", "ექთანი", "რეგისტრატორ", "რეაბილიტაცი", "ფიზიოთერაპ"],
    "pharmacy_biotech": ["pharmacist", "pharmacy", "biotech", "pharma", "laboratory", "gmp", "ფარმაც", "აფთიაქ", "ბიოტექ", "ლაბორატორი"],
    "education_teaching": ["teacher", "lecturer", "tutor", "educator", "pedagogy", "curriculum", "მასწავლებ", "ლექტორ", "პედაგოგ", "ტუტორ", "რეპეტიტორ"],
    "engineering_construction": ["civil engineer", "architect", "autocad", "revit", "construction", "structural", "ინჟინერ", "არქიტექტ", "მშენებლ"],
    "agriculture_food": ["agronomist", "agriculture", "food safety", "haccp", "viticulture", "winemaking", "აგრონომ", "სოფლის მეურნ", "სურსათ", "მეღვინ"],
    "aviation_tourism": ["aviation", "airline", "tourism", "tour operator", "travel agent", "amadeus", "ავიაცი", "ტურიზმ", "ტუროპერატორ", "გიდ"],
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
        "primary_ge": ["გაყიდვები", "Sales", "უძრავი ქონების აგენტი"],
        "adjacent_ge": ["Account Manager", "სატელეფონო გაყიდვები", "Business Development"],
        "remote_int": ["Sales", "Business Development"],
        "is_it_category": False,
        "jobs_ge_cid": 2,
        "djinni_kw": "Sales",
        "dou_cat": "Sales",
        "justjoin_cat": None,
        "domain_kw": ["sales", "business development", "account manager", "account executive", "b2b", "b2c", "real estate", "realtor", "broker", "telesales", "გაყიდვ", "უძრავი ქონებ", "ბროკერ", "კონსულტანტ", "სამედიცინო წარმომადგენელ"],
        "adjacent_kw": ["customer", "crm", "onboarding", "partnerships", "კლიენტებთან ურთიერთობ", "მომხმარებელ"],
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
        "primary_ge": ["სამედიცინო", "რეაბილიტაცია", "Medical"],
        "adjacent_ge": ["კლინიკა", "სამედიცინო წარმომადგენელი", "ფიზიოთერაპევტი"],
        "remote_int": ["Healthcare", "Clinical", "Medical"],
        "is_it_category": False,
        "jobs_ge_cid": 8,
        "djinni_kw": None,
        "dou_cat": None,
        "justjoin_cat": None,
        "domain_kw": ["medical", "hospital", "clinic", "patient", "clinical", "nurse", "pharmacy", "rehabilitation", "physiotherapy", "physical medicine", "სამედიცინო", "კლინიკა", "პაციენტ", "ექთანი", "რეგისტრატორი", "რეაბილიტაცი", "ფიზიოთერაპ"],
        "adjacent_kw": ["reception", "coordinator", "administrator", "სამედიცინო წარმომადგენელ", "ადმინისტრატორი"],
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
    "education_teaching": {
        "primary_ge": ["მასწავლებელი", "ლექტორი", "Teacher"],
        "adjacent_ge": ["ტრენერი", "კოორდინატორი"],
        "remote_int": ["Teacher", "Tutor", "Instructional Designer"],
        "is_it_category": False,
        "jobs_ge_cid": 12,
        "djinni_kw": None,
        "dou_cat": None,
        "justjoin_cat": None,
        "domain_kw": ["teacher", "lecturer", "tutor", "educator", "pedagogy", "curriculum", "მასწავლებ", "ლექტორ", "პედაგოგ", "ტუტორ", "რეპეტიტორ"],
        "adjacent_kw": ["training", "coordinator", "mentor", "academic", "ტრენერ", "ადმინისტრ"],
    },
    "engineering_construction": {
        "primary_ge": ["ინჟინერი", "არქიტექტორი", "Engineer"],
        "adjacent_ge": ["AutoCAD", "მშენებლობა"],
        "remote_int": ["Civil Engineer", "Architect", "BIM"],
        "is_it_category": False,
        "jobs_ge_cid": 11,
        "djinni_kw": None,
        "dou_cat": None,
        "justjoin_cat": None,
        "domain_kw": ["civil engineer", "architect", "autocad", "revit", "bim", "construction", "structural", "ინჟინერ", "არქიტექტ", "მშენებლ"],
        "adjacent_kw": ["project management", "mep", "site engineer", "კოორდინატორ", "პროექტ"],
    },
    "agriculture_food": {
        "primary_ge": ["აგრონომი", "სურსათის უვნებლობა", "Agronomist"],
        "adjacent_ge": ["HACCP", "ტექნოლოგი"],
        "remote_int": ["Food Safety", "Agronomist", "Quality Technologist"],
        "is_it_category": False,
        "jobs_ge_cid": None,
        "djinni_kw": None,
        "dou_cat": None,
        "justjoin_cat": None,
        "domain_kw": ["agronomist", "agriculture", "food safety", "haccp", "viticulture", "winemaking", "აგრონომ", "სოფლის მეურნ", "სურსათ", "მეღვინ"],
        "adjacent_kw": ["quality control", "iso", "laboratory", "ტექნოლოგ", "ხარისხ"],
    },
    "banking_insurance": {
        "primary_ge": ["საკრედიტო", "დაზღვევა", "ბანკი"],
        "adjacent_ge": ["ოპერატორი", "ანალიტიკოსი"],
        "remote_int": ["Credit Analyst", "Insurance Underwriter", "Banking"],
        "is_it_category": False,
        "jobs_ge_cid": 3,
        "djinni_kw": "kw:Finance",
        "dou_cat": "Finance",
        "justjoin_cat": None,
        "domain_kw": ["credit officer", "loan officer", "underwriter", "insurance", "banking", "teller", "საკრედიტ", "დაზღვევ", "საბანკ", "მოლარე"],
        "adjacent_kw": ["finance", "risk", "sales", "client service", "ფინანს", "რისკ"],
    },
    "media_design": {
        "primary_ge": ["დიზაინერი", "Designer", "ჟურნალისტი"],
        "adjacent_ge": ["Figma", "კონტენტი"],
        "remote_int": ["UI/UX Designer", "Graphic Designer", "Video Editor"],
        "is_it_category": False,
        "jobs_ge_cid": 9,
        "djinni_kw": "Design",
        "dou_cat": "Design",
        "justjoin_cat": "ux",
        "domain_kw": ["graphic design", "ui/ux", "figma", "photoshop", "illustrator", "video editor", "journalist", "დიზაინ", "ჟურნალისტ", "მედია"],
        "adjacent_kw": ["marketing", "brand", "smm", "content", "მარკეტინგ", "კონტენტ"],
    },
    "pharmacy_biotech": {
        "primary_ge": ["ფარმაცევტი", "ლაბორატორია", "Pharmacist"],
        "adjacent_ge": ["სამედიცინო წარმომადგენელი", "GMP"],
        "remote_int": ["Pharmacist", "Clinical Research", "Biotech"],
        "is_it_category": False,
        "jobs_ge_cid": 8,
        "djinni_kw": None,
        "dou_cat": None,
        "justjoin_cat": None,
        "domain_kw": ["pharmacist", "pharmacy", "biotech", "pharma", "laboratory", "gmp", "ფარმაც", "აფთიაქ", "ბიოტექ", "ლაბორატორი"],
        "adjacent_kw": ["medical", "quality control", "clinical", "სამედიცინო", "კლინიკ"],
    },
    "aviation_tourism": {
        "primary_ge": ["ტურიზმი", "ტუროპერატორი", "ავიაცია"],
        "adjacent_ge": ["გიდი", "სასტუმრო"],
        "remote_int": ["Travel Consultant", "Tour Operator", "Aviation"],
        "is_it_category": False,
        "jobs_ge_cid": 10,
        "djinni_kw": None,
        "dou_cat": None,
        "justjoin_cat": None,
        "domain_kw": ["aviation", "airline", "tourism", "tour operator", "travel agent", "amadeus", "ავიაცი", "ტურიზმ", "ტუროპერატორ", "გიდ"],
        "adjacent_kw": ["hospitality", "reservations", "customer service", "სასტუმრ", "ჯავშნ"],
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
    "education_teaching": (
        ("განათლების, სწავლებისა და აკადემიური კოორდინაციის მიმართულებით", "სასწავლო მასალების მომზადებას, სტუდენტებთან მუშაობასა და პროგრამების კოორდინაციას", "სასწავლო პროცესის ხარისხის ამაღლებაში"),
        ("education, teaching, and academic coordination", "delivering structured lessons, curriculum design, and learner support", "educational excellence and student outcomes"),
    ),
    "engineering_construction": (
        ("ინჟინერიის, არქიტექტურისა და მშენებლობის მიმართულებით", "საინჟინრო ნახაზების (AutoCAD/Revit) მომზადებას, პროექტების კოორდინაციასა და ტექნიკურ კონტროლს", "საინჟინრო პროექტების სიზუსტესა და უსაფრთხოებაში"),
        ("civil/structural engineering, architecture, and construction", "preparing CAD/BIM documentation, technical specifications, and site coordination", "engineering precision and on-schedule project delivery"),
    ),
    "agriculture_food": (
        ("აგრონომიისა და სურსათის უვნებლობის მიმართულებით", "ხარისხის სტანდარტების (HACCP/ISO), აგროტექნოლოგიური პროცესებისა და წარმოების კონტროლს", "პროდუქციის ხარისხისა და სტანდარტების დაცვაში"),
        ("agronomy, food safety, and agribusiness operations", "maintaining HACCP/ISO quality controls, production tracking, and agricultural standards", "product safety and sustainable yield quality"),
    ),
    "banking_insurance": (
        ("საბანკო ოპერაციების, დაკრედიტებისა და დაზღვევის მიმართულებით", "კლიენტთა პორტფელის მართვას, რისკების შეფასებასა და საბანკო-სადაზღვევო დოკუმენტაციის წარმოებას", "საბანკო და სადაზღვევო სერვისების საიმედოობაში"),
        ("banking, credit analysis, and insurance operations", "evaluating credit/insurance applications, managing client portfolios, and maintaining regulatory accuracy", "portfolio quality and client trust"),
    ),
    "media_design": (
        ("დიზაინის, მედიისა და ვიზუალური კომუნიკაციის მიმართულებით", "ვიზუალური კონცეფციების შექმნას, დიზაინ-სისტემებისა და კონტენტის მომზადებას", "ბრენდის ვიზუალური იდენტობის გაძლიერებაში"),
        ("design, media production, and visual communications", "creating cohesive visual designs, editorial assets, and user-centered layouts", "brand clarity and audience engagement"),
    ),
    "pharmacy_biotech": (
        ("ფარმაციის, ბიოტექნოლოგიისა და ლაბორატორიული საქმის მიმართულებით", "ფარმაცევტული სტანდარტების (GMP), ლაბორატორიული პროტოკოლებისა და ხარისხის კონტროლს", "პროდუქციის უსაფრთხოებასა და კლინიკურ სიზუსტეში"),
        ("pharmacy, biotechnology, and laboratory operations", "executing GMP/GLP protocols, pharmaceutical consultation, and quality analysis", "clinical safety and analytical precision"),
    ),
    "aviation_tourism": (
        ("ტურიზმის, მოგზაურობისა და ავიაციის ოპერაციების მიმართულებით", "ტურისტული პაკეტების დაგეგმვას, დაჯავშნის სისტემების მართვასა და მგზავრთა მომსახურებას", "სტუმრებისა და მგზავრების გამართულ მომსახურებაში"),
        ("aviation, travel operations, and tourism management", "coordinating itineraries, reservation systems, and high-standard passenger service", "seamless travel operations and guest satisfaction"),
    ),
}


def education_text(entry: Dict[str, Any], *, include_institution: bool = False) -> str:
    """One representation for candidate education across discovery, matching and CVs."""
    fields = ["degree", "faculty", "field_of_study", "focus", "thesis_topic"]
    if include_institution:
        fields.append("institution")
    parts = [str(entry.get(k) or "").strip() for k in fields]
    for key in ("modules", "coursework", "relevant_subjects"):
        values = entry.get(key)
        if isinstance(values, str):
            parts.append(values.strip())
        elif isinstance(values, list | tuple):
            parts.extend(v.strip() for v in values if isinstance(v, str))
    return " ".join(dict.fromkeys(v for v in parts if v))
