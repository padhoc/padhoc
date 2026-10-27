-- Demo database in the style of a Fanalists customer: fans of a sports club, their events,
-- orders and marketing consent. All data is generated and fictitious.
--
-- Two schemas:
--   demo     the "customer" tables (what an ETL would fill)
--   sealpod  the views Sealpod is allowed to see: policy lives here
-- and one read-only role, sealpod_reader, that can only use the sealpod schema.
--
-- The demo lives in its own database ("demo") so it never shares a schema with Sealpod's
-- own metadata tables. In production the source database is a different server anyway.

CREATE DATABASE demo;
\connect demo

CREATE SCHEMA IF NOT EXISTS demo;

CREATE TABLE IF NOT EXISTS demo.fans (
    fan_id          bigint PRIMARY KEY,
    email           text NOT NULL,
    phone           text,
    first_name      text NOT NULL,
    last_name       text NOT NULL,
    country         text NOT NULL,
    city            text,
    birth_year      int,
    favourite_team  text,
    tier            text NOT NULL,
    marketing_consent boolean NOT NULL DEFAULT false,
    consent_at      timestamptz,
    created_at      timestamptz NOT NULL,
    internal_score  numeric(6,2)
);

CREATE TABLE IF NOT EXISTS demo.events (
    event_id    bigint PRIMARY KEY,
    name        text NOT NULL,
    event_date  date NOT NULL,
    venue       text NOT NULL,
    capacity    int NOT NULL
);

CREATE TABLE IF NOT EXISTS demo.attendance (
    fan_id      bigint NOT NULL REFERENCES demo.fans(fan_id),
    event_id    bigint NOT NULL REFERENCES demo.events(event_id),
    attended_at timestamptz NOT NULL,
    PRIMARY KEY (fan_id, event_id)
);

CREATE TABLE IF NOT EXISTS demo.orders (
    order_id    bigint PRIMARY KEY,
    fan_id      bigint NOT NULL REFERENCES demo.fans(fan_id),
    amount      numeric(10,2) NOT NULL,
    category    text NOT NULL,
    ordered_at  timestamptz NOT NULL
);

-- ---------------------------------------------------------------------------------------------
-- Generated data (deterministic: setseed)
-- ---------------------------------------------------------------------------------------------
SELECT setseed(0.42);

INSERT INTO demo.fans (fan_id, email, phone, first_name, last_name, country, city, birth_year, favourite_team, tier, marketing_consent, consent_at, created_at, internal_score)
SELECT
    n,
    CASE
        WHEN n % 97 = 0 THEN 'not-an-email-' || n                       -- a few invalid keys
        WHEN n % 101 = 0 THEN 'Fan' || (n - 1) || '@Example.org '       -- duplicates after normalization
        ELSE 'fan' || n || '@example.org'
    END,
    CASE WHEN n % 3 = 0 THEN '+3161' || lpad((n % 1000000)::text, 7, '0') ELSE NULL END,
    (ARRAY['Sanne','Daan','Lotte','Bram','Fleur','Sem','Noor','Luuk','Eva','Milan','Julia','Finn','Tess','Thijs','Isa','Jesse'])[1 + (n * 7) % 16],
    (ARRAY['de Vries','Jansen','Bakker','Visser','Smit','Meijer','de Boer','Mulder','Bos','Vos','Peters','Hendriks','van Dijk','Kok','Dekker','Brouwer'])[1 + (n * 11) % 16],
    (ARRAY['NL','NL','NL','NL','NL','BE','BE','DE','GB','ES'])[1 + (n * 13) % 10],
    (ARRAY['Amsterdam','Rotterdam','Utrecht','Eindhoven','Groningen','Antwerp','Berlin','London','Madrid','Den Haag'])[1 + (n * 17) % 10],
    1950 + (n * 19) % 56,
    (ARRAY['Ajax','PSV','Feyenoord','AZ','FC Twente'])[1 + (n * 23) % 5],
    (ARRAY['bronze','bronze','bronze','silver','silver','gold'])[1 + (n * 29) % 6],
    (n * 31) % 10 < 7,                                                   -- ~70% consent
    CASE WHEN (n * 31) % 10 < 7 THEN timestamp '2024-01-01' + ((n * 37) % 700) * interval '1 day' ELSE NULL END,
    timestamp '2022-01-01' + ((n * 41) % 1400) * interval '1 day',
    round(((n * 43) % 10000) / 100.0, 2)
FROM generate_series(1, 25000) AS n;

INSERT INTO demo.events (event_id, name, event_date, venue, capacity)
SELECT n,
       'Home match ' || n,
       date '2025-01-05' + (n * 9),
       (ARRAY['Arena','Stadium','Dome'])[1 + n % 3],
       20000 + (n * 500) % 30000
FROM generate_series(1, 80) AS n;

INSERT INTO demo.attendance (fan_id, event_id, attended_at)
SELECT f.fan_id, e.event_id, (e.event_date + time '20:00')::timestamptz
FROM demo.fans f
JOIN demo.events e ON (f.fan_id * 53 + e.event_id * 7) % 23 = 0;

INSERT INTO demo.orders (order_id, fan_id, amount, category, ordered_at)
SELECT row_number() OVER (),
       f.fan_id,
       round(((f.fan_id * 59 + g) % 20000) / 100.0 + 5, 2),
       (ARRAY['ticket','merchandise','food','membership'])[1 + (f.fan_id + g) % 4],
       timestamp '2024-06-01' + ((f.fan_id * 61 + g * 97) % 500) * interval '1 day'
FROM demo.fans f
CROSS JOIN generate_series(1, 3) AS g
WHERE (f.fan_id + g) % 4 <> 0;

CREATE INDEX IF NOT EXISTS ix_demo_attendance_fan ON demo.attendance (fan_id);
CREATE INDEX IF NOT EXISTS ix_demo_orders_fan ON demo.orders (fan_id);

-- ---------------------------------------------------------------------------------------------
-- The Sealpod views: the policy. Consent is enforced here, not in the agent's query.
-- ---------------------------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS sealpod;

CREATE OR REPLACE VIEW sealpod.marketing_contacts AS
SELECT f.fan_id,
       f.email,
       f.first_name,
       f.last_name,
       f.country,
       f.city,
       f.favourite_team,
       f.tier,
       f.consent_at,
       f.created_at,
       (SELECT max(a.attended_at) FROM demo.attendance a WHERE a.fan_id = f.fan_id) AS last_event_at,
       (SELECT count(*) FROM demo.attendance a WHERE a.fan_id = f.fan_id) AS events_attended,
       f.internal_score
FROM demo.fans f
WHERE f.marketing_consent;

COMMENT ON VIEW sealpod.marketing_contacts IS 'One row per fan with marketing consent. The consent filter is part of the view.';
COMMENT ON COLUMN sealpod.marketing_contacts.email IS 'Primary e-mail address, the key column';
COMMENT ON COLUMN sealpod.marketing_contacts.tier IS 'Loyalty tier: bronze, silver or gold';
COMMENT ON COLUMN sealpod.marketing_contacts.last_event_at IS 'Most recent attended event, null when never attended';
COMMENT ON COLUMN sealpod.marketing_contacts.internal_score IS 'Internal propensity score; usable in filters, never exported';

CREATE OR REPLACE VIEW sealpod.fan_orders AS
SELECT o.order_id, o.fan_id, o.amount, o.category, o.ordered_at
FROM demo.orders o
JOIN demo.fans f ON f.fan_id = o.fan_id
WHERE f.marketing_consent;

COMMENT ON VIEW sealpod.fan_orders IS 'Orders of consenting fans; join on fan_id';

CREATE OR REPLACE VIEW sealpod.service_contacts AS
SELECT f.fan_id, f.email, f.first_name, f.last_name, f.country, f.tier
FROM demo.fans f;

COMMENT ON VIEW sealpod.service_contacts IS 'All fans regardless of consent, for service and legal notices only';

CREATE OR REPLACE VIEW sealpod.sms_contacts AS
SELECT f.fan_id, f.phone, f.first_name, f.country
FROM demo.fans f
WHERE f.phone IS NOT NULL AND f.marketing_consent;

COMMENT ON VIEW sealpod.sms_contacts IS 'Consenting fans with a phone number (key: phone)';

-- ---------------------------------------------------------------------------------------------
-- Read-only role for Sealpod
-- ---------------------------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sealpod_reader') THEN
        CREATE ROLE sealpod_reader LOGIN PASSWORD 'reader';
    END IF;
END $$;

GRANT USAGE ON SCHEMA sealpod TO sealpod_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA sealpod TO sealpod_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA sealpod GRANT SELECT ON TABLES TO sealpod_reader;
-- The views run with the definer's rights in Postgres by default, so the reader does not need
-- access to the demo schema itself; it cannot even see it.
