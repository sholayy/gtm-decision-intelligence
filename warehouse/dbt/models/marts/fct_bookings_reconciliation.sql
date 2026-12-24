-- The trust anchor. Before any diagnosis, reproduce the reported bookings from
-- source and reconcile the two systems that should agree:
--   calendar_bookings   finance view: recorded bookings, summed by booked date
--   won_amount_by_close CRM view: won opportunity value, summed by close date
-- They diverge only when a won deal was not recorded (or recorded late); that
-- gap is a data-integrity signal, not revenue. Grain: one row per quarter.
with bookings as (
    select
        date_trunc('quarter', booked_at)::date as quarter,
        sum(booked_amount)                      as calendar_bookings,
        count(*)                                as booking_count
    from {{ ref('int_bookings_clean') }}
    where booked_at is not null
    group by 1
),
won as (
    select
        date_trunc('quarter', closed_at)::date  as quarter,
        sum(amount)                             as won_amount_by_close,
        count(*)                                as closed_won_count
    from {{ ref('int_opportunities_clean') }}
    where is_won and closed_at is not null
    group by 1
)
select
    coalesce(b.quarter, w.quarter)                                          as quarter,
    coalesce(b.calendar_bookings, 0)                                        as calendar_bookings,
    coalesce(w.won_amount_by_close, 0)                                      as won_amount_by_close,
    coalesce(w.won_amount_by_close, 0) - coalesce(b.calendar_bookings, 0)   as recording_gap,
    coalesce(w.closed_won_count, 0)                                         as closed_won_count,
    coalesce(b.booking_count, 0)                                            as booking_count
from bookings b
full outer join won w on b.quarter = w.quarter
order by 1
