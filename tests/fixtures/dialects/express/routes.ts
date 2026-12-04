import express from "express";

const router = express.Router();

router.get("/c", (req, res) => {
  res.send("c");
});
