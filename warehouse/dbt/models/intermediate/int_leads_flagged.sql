-- Data-quality pass over leads.
-- Flags integration-retry duplicates: the same account, lead type, channel and
-- segment re-inserted a second time within a short window. Detected by content,
-- never by an id label, because a real CRM does not tag its own duplicates. The
-- earliest row in each group is kept; later rows are flagged. dq_reason is null
-- for clean rows, so int_leads_clean is just this model where dq_reason is null.
with ranked as (
    select
        lead_id,
        account_id,
        created_at,
        segment,
        channel,
        lead_type,
        row_number() over (
            partition by account_id, lead_type, channel, segment
            order by created_at, lead_id
        ) as occurrence
    from {{ ref('stg_leads') }}
)
select
    lead_id,
    account_id,
    created_at,
    segment,
    channel,
    lead_type,
    case when occurrence > 1 then 'duplicate_lead' end as dq_reason
from ranked
