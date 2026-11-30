{{
    config(
        materialized='incremental',
        unique_key='date_added'
    )
}}

-- KEV entries added per day. Incremental: after the first build, each run only
-- processes days newer than what the table already holds.
select
    date_added,
    count(*) as entries_added,
    count(*) filter (where is_ransomware_linked) as ransomware_linked_added
from {{ ref('stg_kev') }}

{% if is_incremental() %}
where date_added > (select max(date_added) from {{ this }})
{% endif %}

group by date_added
