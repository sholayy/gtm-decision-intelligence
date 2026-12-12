"""
Data contracts for the OBSERVABLE GTM dataset.

These six tables are everything the investigation engine is allowed to see:

  accounts                    one row per prospective customer company
  leads                       one row per marketing lead (marketing source)
  opportunities               one row per sales opportunity (CRM source)
  opportunity_stage_history   one row per stage an opp entered, with the date
                              it entered (CRM stage history); this is what makes
                              stage conversion, aging, and velocity measurable
  activities                  one row per sales touch: call, email, meeting
  bookings                    one row per recorded won-deal booking (revenue)

The contract is explicit on purpose. The generator writes exactly these
columns, the loader and dbt models (next increment) read exactly these, and
the tests assert the data matches. Segment and channel are observable
attributes, not answers: the engine may see that a lead is SMB or Enterprise.
What it must discover for itself is that the mix of segments shifted between
quarters. No column anywhere names a planted cause; those live only in the
sealed ground truth.

`CONTRACT` is machine-readable so the integrity tests can check primary keys,
foreign keys, types, and nullability without hand-written assertions per table.
"""
from __future__ import annotations

# Bump when the observable contract itself changes (a column added, a type
# changed). Folded into the data version so a pure contract change is visible.
SCHEMA_VERSION = "1.1"

# The observable pipeline vocabulary. These names appear in the data, so they
# are not answers; both the generator and the validation harness read them here
# so there is one definition of the funnel's shape.
PIPELINE_STAGES = ("Discovery", "Proposal", "Negotiation")
STAGE_WON = "Closed Won"
STAGE_LOST = "Closed Lost"
TERMINAL_STAGES = (STAGE_WON, STAGE_LOST)

# A column is (name, dtype, nullable). dtype is a pandas-friendly string.
CONTRACT: dict[str, dict] = {
    "accounts": {
        "primary_key": "account_id",
        "foreign_keys": {},
        "columns": [
            ("account_id", "string", False),
            ("segment", "string", False),        # SMB | Mid-Market | Enterprise
            ("industry", "string", False),
            ("region", "string", False),
            ("employee_count", "Int64", False),
            ("created_at", "datetime64[ns]", False),
        ],
    },
    "leads": {
        "primary_key": "lead_id",
        "foreign_keys": {"account_id": ("accounts", "account_id")},
        "columns": [
            ("lead_id", "string", False),
            ("account_id", "string", False),
            ("created_at", "datetime64[ns]", False),
            ("segment", "string", False),
            ("channel", "string", False),        # inbound | paid | outbound | partner
            ("lead_type", "string", False),      # demo_request | contact_sales | trial_signup | content_syndication
        ],
    },
    "opportunities": {
        "primary_key": "opportunity_id",
        "foreign_keys": {
            "lead_id": ("leads", "lead_id"),
            "account_id": ("accounts", "account_id"),
        },
        "columns": [
            ("opportunity_id", "string", False),
            ("lead_id", "string", False),
            ("account_id", "string", False),
            ("segment", "string", False),
            ("channel", "string", False),
            ("owner_id", "string", False),
            ("created_at", "datetime64[ns]", False),  # opp created = lead qualified; later than the lead
            ("stage", "string", False),          # current stage: Discovery | Proposal | Negotiation | Closed Won | Closed Lost
            ("amount", "float64", False),        # won: booked value; lost/open: quoted value
            ("closed_at", "datetime64[ns]", True),  # null while still open at cutoff
            ("is_won", "boolean", False),
        ],
    },
    "opportunity_stage_history": {
        "primary_key": "stage_event_id",
        "foreign_keys": {
            "opportunity_id": ("opportunities", "opportunity_id"),
        },
        "columns": [
            ("stage_event_id", "string", False),
            ("opportunity_id", "string", False),
            ("stage", "string", False),          # Discovery | Proposal | Negotiation | Closed Won | Closed Lost
            ("entered_at", "datetime64[ns]", False),
        ],
    },
    "activities": {
        "primary_key": "activity_id",
        "foreign_keys": {
            "opportunity_id": ("opportunities", "opportunity_id"),
            "owner_id": None,  # owner is a free label, not its own table in v1
        },
        "columns": [
            ("activity_id", "string", False),
            ("opportunity_id", "string", False),
            ("owner_id", "string", False),
            ("activity_at", "datetime64[ns]", False),
            ("activity_type", "string", False),  # call | email | meeting
            ("note", "string", True),            # short free text, for later signal extraction
        ],
    },
    "bookings": {
        "primary_key": "booking_id",
        # opportunity_id is a foreign key EXCEPT for deliberately seeded orphan
        # bookings (an operational anomaly); the integrity test allows exactly
        # the orphans recorded in the ground-truth anomaly registry.
        "primary_key_may_duplicate": True,  # duplicate-booking anomaly re-uses ids
        "foreign_keys": {
            "opportunity_id": ("opportunities", "opportunity_id"),
            "account_id": ("accounts", "account_id"),
        },
        "columns": [
            ("booking_id", "string", False),
            ("opportunity_id", "string", False),
            ("account_id", "string", False),
            ("booked_amount", "float64", False),
            ("booked_at", "datetime64[ns]", True),   # null when recording was missed (concealment)
            ("currency", "string", False),
        ],
    },
}

TABLES = tuple(CONTRACT.keys())


def columns(table: str) -> list[str]:
    return [c[0] for c in CONTRACT[table]["columns"]]
