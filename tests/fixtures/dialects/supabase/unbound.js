const rows = Array.from(document.querySelectorAll('.x'));
const pairs = Object.fromEntries(list);
const db = getClient();
const q = db.from('secret').select('*');
