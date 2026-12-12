-- One row per recorded booking, typed from raw text.
-- booked_at is null when recording was missed or late (the concealment anomaly).
select
    booking_id,
    opportunity_id,
    account_id,
    booked_amount::numeric(14,2)       as booked_amount,
    nullif(booked_at, '')::timestamp   as booked_at,
    currency
from {{ source('raw', 'bookings') }}
