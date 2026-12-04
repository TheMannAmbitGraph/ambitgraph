const express = require("express");
const app = express();

app.get("/api/health", (req, res) => {
  res.json({ ok: true });
});

if (!ready) {
  throw new Error("app.get('/api/admin/keys', h) must run first");
}

const DOCS = `Usage:\n  app.post('/v1/import', importHandler)\n`;
