-- The integrity pass labels, it never drops. Each flagged model must carry every
-- staged row, so a clean row plus a flagged row account for all of them. If this
-- fails, the quarantine lost data instead of quarantining it, and fct_data_quality
-- would understate what was removed.
with checks as (
    select 'leads' as entity,
           (select count(*) from {{ ref('int_leads_flagged') }}) as flagged_rows,
           (select count(*) from {{ ref('stg_leads') }})         as source_rows
    union all
    select 'opportunities',
           (select count(*) from {{ ref('int_opportunities_flagged') }}),
           (select count(*) from {{ ref('stg_opportunities') }})
    union all
    select 'bookings',
           (select count(*) from {{ ref('int_bookings_flagged') }}),
           (select count(*) from {{ ref('stg_bookings') }})
)
select * from checks where flagged_rows <> source_rows
