-- One row per asset with its open KEV exposure counts and a simple risk score.
with assets as (
    select * from {{ ref('stg_assets') }}
),

exposure as (
    select
        asset_id,
        count(*) filter (where not is_patched_since_listing) as open_exposures,
        count(*) filter (where is_overdue) as overdue_exposures,
        count(*) filter (where not is_patched_since_listing and is_ransomware_linked)
            as open_ransomware_exposures,
        max(days_overdue) as max_days_overdue
    from {{ ref('fct_asset_exposure') }}
    group by asset_id
),

weights as (
    select * from {{ ref('criticality_weights') }}
)

select
    assets.asset_id,
    assets.hostname,
    assets.business_unit,
    assets.environment,
    assets.criticality,
    assets.is_internet_facing,
    assets.owner_team,
    coalesce(exposure.open_exposures, 0) as open_exposures,
    coalesce(exposure.overdue_exposures, 0) as overdue_exposures,
    coalesce(exposure.open_ransomware_exposures, 0) as open_ransomware_exposures,
    coalesce(exposure.max_days_overdue, 0) as max_days_overdue,
    weights.weight
        * (coalesce(exposure.overdue_exposures, 0) + 2 * coalesce(exposure.open_ransomware_exposures, 0))
        * case when assets.is_internet_facing then 2 else 1 end as risk_score
from assets
left join exposure on assets.asset_id = exposure.asset_id
left join weights on assets.criticality = weights.criticality
