const express = require("express");
const app = express();

app.get("/a", function (req, res) {
  res.send("a");
});

app.post("/b", function (req, res) {
  res.send("b");
});

app.use("/admin", function (req, res, next) {
  next();
});
