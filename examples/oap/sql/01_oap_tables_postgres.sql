-- Canonical Open Audience Protocol (OAP v0.5) tables with generated demo data.
--
-- One table per OAP entity, as a lakehouse or ETL pipeline would land them after mapping
-- ticketing, access control, webshop and membership sources onto OAP: profiles with typed
-- identifiers and consent records (purpose, status, channel, legal basis), organizations,
-- places, events, offers, orders, tickets and signals. All data is fictitious; dates are
-- relative to the day the file is loaded so the demo segments always have members.
--
-- Run in an empty database (psql -f). The views Padhoc may see are in 02_padhoc_views.sql,
-- which runs unchanged on PostgreSQL and Trino; 03_postgres_reader.sql adds the read-only role.

CREATE SCHEMA IF NOT EXISTS oap;

CREATE TABLE oap.profiles (
    profile_id  text PRIMARY KEY,
    city        text,
    language    text,
    created_at  timestamptz NOT NULL
);

CREATE TABLE oap.profile_identifiers (
    profile_id          text NOT NULL REFERENCES oap.profiles,
    type                text NOT NULL,          -- email, phone, external_id
    value               text NOT NULL,
    primary_identifier  boolean NOT NULL DEFAULT false,
    verified            boolean NOT NULL DEFAULT false,
    source              text NOT NULL
);

CREATE TABLE oap.consents (
    profile_id   text NOT NULL REFERENCES oap.profiles,
    purpose      text NOT NULL,                  -- marketing, service, ...
    status       text NOT NULL,                  -- granted, withdrawn
    channel      text NOT NULL,                  -- email, sms, ads, ...
    legal_basis  text NOT NULL,                  -- consent, contract, legitimate_interest
    recorded_at  timestamptz NOT NULL,
    source       text NOT NULL
);

CREATE TABLE oap.organizations (
    organization_id  text PRIMARY KEY,
    name             text NOT NULL,
    type             text NOT NULL
);

CREATE TABLE oap.places (
    place_id   text PRIMARY KEY,
    name       text NOT NULL,
    latitude   double precision,
    longitude  double precision
);

CREATE TABLE oap.events (
    event_id      text PRIMARY KEY,
    name          text NOT NULL,
    start_date    timestamptz NOT NULL,
    event_status  text NOT NULL,
    place_id      text REFERENCES oap.places,
    organizer_id  text REFERENCES oap.organizations
);

CREATE TABLE oap.offers (
    offer_id        text PRIMARY KEY,
    event_id        text NOT NULL REFERENCES oap.events,
    name            text NOT NULL,
    price           numeric(10, 2) NOT NULL,
    price_currency  text NOT NULL,
    category        text NOT NULL,
    availability    text NOT NULL
);

CREATE TABLE oap.orders (
    order_id         text PRIMARY KEY,
    profile_id       text NOT NULL REFERENCES oap.profiles,
    event_id         text REFERENCES oap.events,
    organization_id  text REFERENCES oap.organizations,
    status           text NOT NULL,
    channel          text NOT NULL,
    payment_method   text NOT NULL,
    total            numeric(10, 2) NOT NULL,
    currency         text NOT NULL,
    created_at       timestamptz NOT NULL
);

CREATE TABLE oap.tickets (
    ticket_id       text PRIMARY KEY,
    offer_id        text NOT NULL REFERENCES oap.offers,
    event_id        text NOT NULL REFERENCES oap.events,
    profile_id      text NOT NULL REFERENCES oap.profiles,
    order_id        text NOT NULL REFERENCES oap.orders,
    status          text NOT NULL,
    total_price     numeric(10, 2) NOT NULL,
    price_currency  text NOT NULL
);

CREATE TABLE oap.signals (
    id           text PRIMARY KEY,
    type         text NOT NULL,                  -- the OAP core signal vocabulary
    occurred_at  timestamptz NOT NULL,
    source       text NOT NULL,
    profile_id   text NOT NULL REFERENCES oap.profiles,
    event_id     text,
    ticket_id    text,
    order_id     text,
    value        numeric(10, 2),
    currency     text,
    channel      text
);

-- --- generated data -------------------------------------------------------------------------

INSERT INTO oap.organizations VALUES
    ('org-club', 'FC Example', 'SportsClub'),
    ('org-venue', 'Example Arena', 'Venue');

INSERT INTO oap.places VALUES
    ('place-arena', 'Example Arena', 52.314, 4.942),
    ('place-hall', 'Example Hall', 52.090, 5.121);

-- 80 events, one a week over a season and a half, the last 8 still to come.
INSERT INTO oap.events
SELECT 'event-' || k,
       CASE WHEN k % 4 = 0 THEN 'Concert night ' || k ELSE 'Home match ' || k END,
       date_trunc('day', now()) + ((k - 72) * 7) * interval '1 day' + interval '19 hours',
       'EventScheduled',
       CASE WHEN k % 4 = 0 THEN 'place-hall' ELSE 'place-arena' END,
       CASE WHEN k % 4 = 0 THEN 'org-venue' ELSE 'org-club' END
FROM generate_series(1, 80) AS k;

INSERT INTO oap.offers
SELECT 'offer-' || k || '-' || tier, 'event-' || k, initcap(tier),
       CASE tier WHEN 'regular' THEN 25.00 ELSE 80.00 END, 'EUR', tier, 'InStock'
FROM generate_series(1, 80) AS k, unnest(ARRAY['regular', 'vip']) AS tier;

-- 3,000 profiles.
INSERT INTO oap.profiles
SELECT 'p-' || lpad(i::text, 5, '0'),
       (ARRAY['Amsterdam', 'Rotterdam', 'Utrecht', 'Eindhoven', 'Antwerpen'])[1 + i % 5],
       CASE WHEN i % 6 = 0 THEN 'en' ELSE 'nl' END,
       now() - (i % 720) * interval '1 day'
FROM generate_series(1, 3000) AS i;

INSERT INTO oap.profile_identifiers
SELECT 'p-' || lpad(i::text, 5, '0'), 'email', 'fan' || i || '@example.org', true, i % 25 <> 0, 'ticketing'
FROM generate_series(1, 3000) AS i
UNION ALL
SELECT 'p-' || lpad(i::text, 5, '0'), 'phone', '+3160' || lpad(i::text, 7, '0'), false, true, 'webshop'
FROM generate_series(1, 3000) AS i WHERE i % 3 = 0
UNION ALL
SELECT 'p-' || lpad(i::text, 5, '0'), 'external_id', 'tm-' || i, false, true, 'ticketing'
FROM generate_series(1, 3000) AS i;

-- Consent per purpose and channel: e-mail marketing for most, advertising for a third, a few
-- withdrawals recorded later, service e-mail for everyone on the basis of the contract.
INSERT INTO oap.consents
SELECT 'p-' || lpad(i::text, 5, '0'), 'marketing', 'granted', 'email', 'consent',
       now() - (i % 720) * interval '1 day', 'ticketing'
FROM generate_series(1, 3000) AS i WHERE i % 5 <> 0
UNION ALL
SELECT 'p-' || lpad(i::text, 5, '0'), 'marketing', 'withdrawn', 'email', 'consent',
       now() - (i % 30) * interval '1 day', 'preference_center'
FROM generate_series(1, 3000) AS i WHERE i % 17 = 0
UNION ALL
SELECT 'p-' || lpad(i::text, 5, '0'), 'marketing', 'granted', 'ads', 'consent',
       now() - (i % 400) * interval '1 day', 'webshop'
FROM generate_series(1, 3000) AS i WHERE i % 3 = 0
UNION ALL
SELECT 'p-' || lpad(i::text, 5, '0'), 'service', 'granted', 'email', 'contract',
       now() - (i % 720) * interval '1 day', 'ticketing'
FROM generate_series(1, 3000) AS i;

-- Tickets: each profile goes to every seventh event, offset by its number, until the event
-- where it drops off (a fifth of the profiles stopped coming over a year ago); VIP for one in
-- nine. One order per ticket.
CREATE TEMP TABLE generated_tickets AS
SELECT i, k,
       'p-' || lpad(i::text, 5, '0') AS profile_id,
       'event-' || k AS event_id,
       'offer-' || k || '-' || CASE WHEN i % 9 = 0 THEN 'vip' ELSE 'regular' END AS offer_id,
       CASE WHEN i % 9 = 0 THEN 80.00 ELSE 25.00 END AS price,
       'order-' || i || '-' || k AS order_id,
       'ticket-' || i || '-' || k AS ticket_id
FROM generate_series(1, 3000) AS i, generate_series(1, 80) AS k
WHERE (i + k) % 7 = 0 AND i % 10 <> 0 AND k <= 80 - (i % 5) * 15;

INSERT INTO oap.orders
SELECT t.order_id, t.profile_id, t.event_id,
       CASE WHEN t.k % 4 = 0 THEN 'org-venue' ELSE 'org-club' END,
       'completed', CASE WHEN t.i % 2 = 0 THEN 'web' ELSE 'app' END,
       CASE WHEN t.i % 3 = 0 THEN 'ideal' ELSE 'card' END,
       t.price, 'EUR',
       least(e.start_date - ((t.i % 20) + 1) * interval '1 day', now() - ((t.i % 10) + 1) * interval '1 day')
FROM generated_tickets t JOIN oap.events e ON e.event_id = t.event_id;

INSERT INTO oap.tickets
SELECT ticket_id, offer_id, event_id, profile_id, order_id, 'valid', price, 'EUR'
FROM generated_tickets;

-- Signals, in the OAP core vocabulary.
INSERT INTO oap.signals
SELECT 'sig-buy-' || t.ticket_id, 'ticket_purchased', o.created_at, 'ticketing', t.profile_id,
       t.event_id, t.ticket_id, t.order_id, t.price, 'EUR', o.channel
FROM generated_tickets t JOIN oap.orders o ON o.order_id = t.order_id
UNION ALL
SELECT 'sig-scan-' || t.ticket_id, 'ticket_scanned', e.start_date - interval '30 minutes', 'access_control',
       t.profile_id, t.event_id, t.ticket_id, NULL, NULL, NULL, NULL
FROM generated_tickets t JOIN oap.events e ON e.event_id = t.event_id
WHERE e.start_date < now() AND (t.i + t.k) % 5 <> 0
UNION ALL
SELECT 'sig-merch-' || i, 'merch_purchased', now() - (i % 200) * interval '1 day', 'webshop',
       'p-' || lpad(i::text, 5, '0'), NULL, NULL, NULL, 35.00, 'EUR', 'web'
FROM generate_series(1, 3000) AS i WHERE i % 11 = 0
UNION ALL
SELECT 'sig-member-' || i, 'membership_started', now() - (300 + i % 300) * interval '1 day', 'membership',
       'p-' || lpad(i::text, 5, '0'), NULL, NULL, NULL, 120.00, 'EUR', NULL
FROM generate_series(1, 3000) AS i WHERE i % 4 = 0
UNION ALL
SELECT 'sig-lapse-' || i, 'membership_lapsed', now() - (i % 60) * interval '1 day', 'membership',
       'p-' || lpad(i::text, 5, '0'), NULL, NULL, NULL, NULL, NULL, NULL
FROM generate_series(1, 3000) AS i WHERE i % 8 = 0
UNION ALL
SELECT 'sig-abandon-' || i, 'checkout_abandoned', now() - (i % 6) * interval '1 day', 'ticketing',
       'p-' || lpad(i::text, 5, '0'), 'event-76', NULL, NULL, 25.00, 'EUR', 'web'
FROM generate_series(1, 3000) AS i WHERE i % 13 = 0
UNION ALL
SELECT 'sig-click-' || i, 'email_clicked', now() - (i % 120) * interval '1 day', 'esp',
       'p-' || lpad(i::text, 5, '0'), NULL, NULL, NULL, NULL, NULL, 'email'
FROM generate_series(1, 3000) AS i WHERE i % 6 = 0;

DROP TABLE generated_tickets;

-- A lakehouse has no indexes; a PostgreSQL copy of the model wants these.
CREATE INDEX ON oap.profile_identifiers (profile_id);
CREATE INDEX ON oap.consents (profile_id, purpose, channel);
CREATE INDEX ON oap.signals (profile_id, type);
CREATE INDEX ON oap.signals (ticket_id) WHERE type = 'ticket_scanned';
CREATE INDEX ON oap.tickets (profile_id);
ANALYZE;
