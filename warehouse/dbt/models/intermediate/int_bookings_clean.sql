-- Bookings with the data-quality anomalies removed. What the reconciliation mart
-- reads, so orphan, mismatched and duplicate bookings never inflate revenue.
select
    booking_id,
    opportunity_id,
    account_id,
    booked_amount,
    booked_at,
    currency
from {{ ref('int_bookings_flagged') }}
where dq_reason is null
