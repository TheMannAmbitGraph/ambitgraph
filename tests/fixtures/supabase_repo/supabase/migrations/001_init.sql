-- The one migration this repo carries.
CREATE TABLE profiles (
  id uuid PRIMARY KEY,
  owner uuid NOT NULL,
  full_name text NOT NULL
);

CREATE OR REPLACE FUNCTION recent_orders(uid uuid)
RETURNS numeric AS $$
  SELECT sum(total) FROM profiles WHERE owner = uid;
$$ LANGUAGE sql STABLE;
