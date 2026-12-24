-- Reconciliation: the mart's calendar bookings must equal the CLEAN booking
-- source, quarter by quarter. Clean is the source of truth the marts read, after
-- orphan, mismatched and duplicate bookings are quarantined. If the mart's
-- aggregation dropped, altered, or double-counted a row on the way through, these
-- diverge and this test fails (dbt tests pass on zero rows). Conservation of raw
-- into clean plus flagged is checked separately, so a leader can trust both that
-- the number ties to its input and that nothing was silently discarded.
with mart as (
    select quarter, calendar_bookings
    from {{ ref('fct_bookings_reconciliation') }}
),
source_clean as (
    select
        date_trunc('quarter', booked_at)::date as quarter,
        sum(booked_amount)                     as src_bookings
    from {{ ref('int_bookings_clean') }}
    where booked_at is not null
    group by 1
)
select
    m.quarter,
    m.calendar_bookings,
    s.src_bookings,
    m.calendar_bookings - s.src_bookings as difference
from mart m
join source_clean s on m.quarter = s.quarter
where abs(m.calendar_bookings - s.src_bookings) > 0.01
