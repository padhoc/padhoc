-- The model and the policy on top of the canonical OAP tables. Runs unchanged on PostgreSQL
-- and on Trino (with the lakehouse catalog as the session catalog): row_number() instead of
-- DISTINCT ON, FILTER clauses, no casts to engine-specific types. Trino views run with the
-- rights of their owner by default, like PostgreSQL views.
--
--   oap_model  derived per-profile facts; Padhoc's user gets no access here
--   padhoc     the views Padhoc may see: consent per purpose and channel is applied here, so a
--              query can never forget it
--
-- Every timestamp is a fact (last scan, last purchase); windows such as "the last 365 days"
-- belong in catalog segments, relative to :asof, so a snapshot can be replayed.

CREATE SCHEMA IF NOT EXISTS oap_model;
CREATE SCHEMA IF NOT EXISTS padhoc;

-- The verified primary e-mail address of each profile, lowercased.
CREATE OR REPLACE VIEW oap_model.primary_email AS
SELECT profile_id, email
FROM (
    SELECT profile_id,
           lower(trim(value)) AS email,
           row_number() OVER (
               PARTITION BY profile_id ORDER BY primary_identifier DESC, value
           ) AS rank
    FROM oap.profile_identifiers
    WHERE type = 'email' AND verified
) ranked
WHERE rank = 1;

-- The latest consent record per profile, purpose and channel. When two records share a
-- timestamp, anything but 'granted' wins: an unordered tie would let engines (or two runs of
-- one engine) disagree about whether someone may be mailed.
CREATE OR REPLACE VIEW oap_model.consent_latest AS
SELECT profile_id, purpose, channel, status, legal_basis, recorded_at
FROM (
    SELECT profile_id, purpose, channel, status, legal_basis, recorded_at,
           row_number() OVER (
               PARTITION BY profile_id, purpose, channel
               ORDER BY recorded_at DESC, CASE WHEN status = 'granted' THEN 1 ELSE 0 END, status
           ) AS rank
    FROM oap.consents
) ranked
WHERE rank = 1;

-- One row per profile: what the signals, orders and memberships say about it.
CREATE OR REPLACE VIEW oap_model.fan_profile AS
WITH activity AS (
    SELECT profile_id,
           count(*) FILTER (WHERE type = 'ticket_purchased') AS tickets_bought,
           count(*) FILTER (WHERE type = 'ticket_scanned') AS events_attended,
           max(occurred_at) FILTER (WHERE type = 'ticket_scanned') AS last_scanned_at,
           max(occurred_at) FILTER (WHERE type = 'ticket_purchased') AS last_ticket_purchase_at,
           count(*) FILTER (WHERE type = 'merch_purchased') AS merch_orders,
           max(occurred_at) FILTER (WHERE type = 'checkout_abandoned') AS last_checkout_abandoned_at,
           max(occurred_at) FILTER (WHERE type = 'email_clicked') AS last_email_click_at
    FROM oap.signals
    GROUP BY profile_id
),
membership AS (
    SELECT profile_id,
           CASE type
               WHEN 'membership_started' THEN 'active'
               WHEN 'membership_renewed' THEN 'active'
               WHEN 'membership_lapsed' THEN 'lapsed'
               ELSE 'cancelled'
           END AS membership_status,
           occurred_at AS membership_changed_at
    FROM (
        SELECT profile_id, type, occurred_at,
               row_number() OVER (
                   PARTITION BY profile_id
                   ORDER BY occurred_at DESC,
                            CASE type WHEN 'membership_cancelled' THEN 0
                                      WHEN 'membership_lapsed' THEN 1
                                      WHEN 'membership_renewed' THEN 2
                                      ELSE 3 END
               ) AS rank
        FROM oap.signals
        WHERE type IN (
            'membership_started', 'membership_renewed', 'membership_lapsed', 'membership_cancelled'
        )
    ) ranked
    WHERE rank = 1
),
spend AS (
    SELECT profile_id, sum(total) AS total_spend
    FROM oap.orders
    WHERE status = 'completed'
    GROUP BY profile_id
)
SELECT p.profile_id,
       e.email,
       p.city,
       p.language,
       p.created_at AS first_seen,
       coalesce(a.tickets_bought, 0) AS tickets_bought,
       coalesce(a.events_attended, 0) AS events_attended,
       a.last_scanned_at,
       a.last_ticket_purchase_at,
       coalesce(a.merch_orders, 0) AS merch_orders,
       a.last_checkout_abandoned_at,
       a.last_email_click_at,
       coalesce(m.membership_status, 'none') AS membership_status,
       m.membership_changed_at,
       coalesce(s.total_spend, 0) AS total_spend
FROM oap.profiles p
LEFT JOIN oap_model.primary_email e ON e.profile_id = p.profile_id
LEFT JOIN activity a ON a.profile_id = p.profile_id
LEFT JOIN membership m ON m.profile_id = p.profile_id
LEFT JOIN spend s ON s.profile_id = p.profile_id;

-- Marketing by e-mail: only profiles whose latest marketing/email consent is granted.
CREATE OR REPLACE VIEW padhoc.fan_email_contacts AS
SELECT f.profile_id, f.email, f.city, f.language, f.first_seen,
       f.tickets_bought, f.events_attended, f.last_scanned_at, f.last_ticket_purchase_at,
       f.merch_orders, f.last_checkout_abandoned_at, f.last_email_click_at,
       f.membership_status, f.membership_changed_at, f.total_spend,
       c.recorded_at AS consent_recorded_at
FROM oap_model.fan_profile f
JOIN oap_model.consent_latest c
  ON c.profile_id = f.profile_id
 AND c.purpose = 'marketing' AND c.channel = 'email' AND c.status = 'granted'
WHERE f.email IS NOT NULL;

-- Advertising audiences: a separate consent (marketing/ads); an e-mail opt-in does not cover it.
CREATE OR REPLACE VIEW padhoc.fan_ads_contacts AS
SELECT f.profile_id, f.email, f.city, f.events_attended, f.last_scanned_at,
       f.membership_status, f.total_spend
FROM oap_model.fan_profile f
JOIN oap_model.consent_latest c
  ON c.profile_id = f.profile_id
 AND c.purpose = 'marketing' AND c.channel = 'ads' AND c.status = 'granted'
WHERE f.email IS NOT NULL;

-- Service messages and legal notices: everyone with a verified address, few columns.
CREATE OR REPLACE VIEW padhoc.fan_service_contacts AS
SELECT profile_id, email, city, language
FROM oap_model.fan_profile
WHERE email IS NOT NULL;

-- One row per ticket: who bought what for which event, and whether they came in.
CREATE OR REPLACE VIEW padhoc.fan_event_attendance AS
SELECT t.profile_id,
       t.event_id,
       e.name AS event_name,
       e.start_date AS event_start,
       e.organizer_id,
       o.category AS offer_category,
       r.created_at AS purchased_at,
       s.ticket_id IS NOT NULL AS scanned
FROM oap.tickets t
JOIN oap.events e ON e.event_id = t.event_id
JOIN oap.offers o ON o.offer_id = t.offer_id
JOIN oap.orders r ON r.order_id = t.order_id
LEFT JOIN (
    SELECT DISTINCT ticket_id FROM oap.signals WHERE type = 'ticket_scanned'
) s ON s.ticket_id = t.ticket_id
WHERE t.status = 'valid';
