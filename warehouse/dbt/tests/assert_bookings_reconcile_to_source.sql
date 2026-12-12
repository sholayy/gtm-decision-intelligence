-- Reconciliation: the mart's calendar bookings must equal the RAW source,
-- quarter by quarter. If staging dropped, altered, or double-counted a row on
-- the way through, these diverge and this test fails (dbt tests pass on zero
-- rows). This is what lets a leader trust the number before reading a finding.
with mart as (
    select quarter, calendar_bookings
    from {{ ref('fct_bookings_reconciliation') }}
),
source_direct as (
    select
        date_trunc('quarter', nullif(booked_at, '')::timestamp)::date as quarter,
        sum(booked_amount::numeric)                                   as src_bookings
    from {{ source('raw', 'bookings') }}
    where nullif(booked_at, '') is not null
    group by 1
)
select
    m.quarter,
    m.calendar_bookings,
    s.src_bookings,
    m.calendar_bookings - s.src_bookings as difference
from mart m
join source_direct s on m.quarter = s.quarter
where abs(m.calendar_bookings - s.src_bookings) > 0.01
