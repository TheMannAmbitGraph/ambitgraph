const express = require("express");
const app = express();

app.use(cors());
app.use(express.json());
app.use(express.urlencoded({ extended: true }));
app.use("/admin", adminRouter);

app.get("/api/health", (req, res) => {
  res.json({ ok: true });
});
