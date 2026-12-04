-- Stores registered garage items.
CREATE TABLE garage_items (
    id INT PRIMARY KEY,
    name VARCHAR(100)
);

CREATE VIEW active_items AS SELECT * FROM garage_items WHERE active = 1;

CREATE INDEX idx_items_name ON garage_items (name);
