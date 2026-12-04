import type { Router } from 'express';

const router = Router();

router.get('/never-bound', (req, res) => {
  res.json([]);
});
