-- Data-quality report: what the integrity layer caught, by entity and reason.
-- Every row counted here was removed from the clean models the marts read, so it
-- never touches a metric. This is the standing check a reviewer looks at first:
-- the junk the pipeline refuses to reason on, named and counted, rather than a
-- clean number with no account of what was thrown out.
with flagged as (
    select 'leads'         as entity, lead_id        as record_id, dq_reason
    from {{ ref('int_leads_flagged') }}        where dq_reason is not null
    union all
    select 'opportunities' as entity, opportunity_id as record_id, dq_reason
    from {{ ref('int_opportunities_flagged') }} where dq_reason is not null
    union all
    select 'bookings'      as entity, booking_id     as record_id, dq_reason
    from {{ ref('int_bookings_flagged') }}     where dq_reason is not null
)
select
    entity,
    dq_reason,
    count(*) as records_flagged
from flagged
group by entity, dq_reason
order by entity, dq_reason
