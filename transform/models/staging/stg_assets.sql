select
    asset_id,
    hostname,
    business_unit,
    environment,
    criticality,
    internet_facing as is_internet_facing,
    owner_team
from {{ source('security', 'assets') }}
