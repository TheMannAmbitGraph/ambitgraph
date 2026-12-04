-- The one migration this repo carries.
CREATE TABLE orders (
  id uuid PRIMARY KEY,
  owner uuid NOT NULL,
  total numeric NOT NULL
);
