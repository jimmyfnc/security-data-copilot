-- One row per actively exploited CVE. Light cleaning only: clear names and types.
select
    cve_id,
    vendor,
    product,
    vulnerability_name,
    description,
    required_action,
    date_added,
    due_date,
    date_diff('day', date_added, due_date) as days_to_remediate,
    ransomware_use = 'Known' as is_ransomware_linked,
    cwes,
    notes
from {{ source('security', 'kev') }}
