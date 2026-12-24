-- Data-quality pass over bookings, the revenue source and the most anomaly-prone
-- table. Flags, in priority order:
--   orphan_booking    the booking's opportunity does not exist
--   amount_mismatch   booked amount differs from the opportunity's amount
--   duplicate_booking the same deal booked more than once (extra rows per opp)
-- All detected by structure, never by an id label. A deal is booked once in v1,
-- so a second booking on the same opportunity is a duplicate. dq_reason is null
-- for clean rows.
with joined as (
    select
        bk.booking_id,
        bk.opportunity_id,
        bk.account_id,
        bk.booked_amount,
        bk.booked_at,
        bk.currency,
        o.amount as opportunity_amount,
        (o.opportunity_id is null) as is_orphan
    from {{ ref('stg_bookings') }} bk
    left join {{ ref('stg_opportunities') }} o
        on o.opportunity_id = bk.opportunity_id
),
ranked as (
    select
        joined.*,
        row_number() over (
            partition by opportunity_id
            order by booked_at nulls last, booking_id
        ) as occurrence_on_opp
    from joined
)
select
    booking_id,
    opportunity_id,
    account_id,
    booked_amount,
    booked_at,
    currency,
    case
        when is_orphan then 'orphan_booking'
        when opportunity_amount is not null
             and abs(booked_amount - opportunity_amount) > 1.00 then 'amount_mismatch'
        when occurrence_on_opp > 1 then 'duplicate_booking'
    end as dq_reason
from ranked
