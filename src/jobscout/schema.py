"""The ten metadata dimensions captured for every listing (raw field names as scraped)."""

RAW_FIELDS = (
    "Designation",  # job title
    "Name",  # company name
    "Location",  # "City, State, Country" (any part may be missing)
    "employment_type",  # Full-time / Internship / Contract / Temporary
    "work_type",  # On-site / Remote / Hybrid
    "applicants",  # e.g. "Over 100 applicants", "47 applicants"
    "Industry",  # company industry as LinkedIn shows it
    "Employee_count",  # e.g. "1,001-5,000 employees", "10,001+ employees"
    "LinkedIn_Followers",  # e.g. "1,234,567 followers"
    "date",  # when the listing was scraped (UTC)
)

EMPLOYMENT_TYPES = ("Full-time", "Part-time", "Internship", "Contract", "Temporary")
WORK_TYPES = ("On-site", "Remote", "Hybrid")
