-- Leads with the data-quality anomalies removed. This is what the marts read, so
-- no metric is ever computed on a flagged row. The flags themselves live in
-- int_leads_flagged and are reported by fct_data_quality.
select
    lead_id,
    account_id,
    created_at,
    segment,
    channel,
    lead_type
from {{ ref('int_leads_flagged') }}
where dq_reason is null
