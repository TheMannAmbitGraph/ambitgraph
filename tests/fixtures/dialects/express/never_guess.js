const express = require("express");
const app = express();

app.get(`/x/${1}`, function (req, res) {
  res.send("no");
});

function handler(res) {
  res.get("Content-Type");
}

const m = new Map();
m.get("k");
