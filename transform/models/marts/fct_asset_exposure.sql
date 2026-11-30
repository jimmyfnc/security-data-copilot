-- One row per asset and KEV entry, where the asset runs the affected product.
with software as (
    select * from {{ ref('stg_asset_software') }}
),

kev as (
    select * from {{ ref('stg_kev') }}
),

matched as (
    select
        md5(cast(software.asset_id as varchar) || '|' || kev.cve_id) as exposure_id,
        software.asset_id,
        kev.cve_id,
        software.vendor,
        software.product,
        software.version,
        software.last_patched,
        kev.date_added,
        kev.due_date,
        kev.is_ransomware_linked,
        software.last_patched >= kev.date_added as is_patched_since_listing
    from software
    inner join kev
        on software.vendor = kev.vendor
        and software.product = kev.product
)

select
    *,
    not is_patched_since_listing and due_date < {{ as_of_date() }} as is_overdue,
    case
        when not is_patched_since_listing and due_date < {{ as_of_date() }}
            then date_diff('day', due_date, {{ as_of_date() }})
        else 0
    end as days_overdue
from matched
