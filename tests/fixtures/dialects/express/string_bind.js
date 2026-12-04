const express = require("express");
const app = express();

app.get("/real", function (req, res) {});

const DOCS = `const fake = express();\nfake.get('/fabricated', h)\n`;
