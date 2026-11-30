select
    asset_id,
    vendor,
    product,
    version,
    last_patched
from {{ source('security', 'asset_software') }}
