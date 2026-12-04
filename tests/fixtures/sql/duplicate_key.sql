INSERT INTO garage_items (id, name) VALUES (1, 'x')
ON DUPLICATE KEY UPDATE name = 'x';
