import { NextFunction, Request, Response, Router } from 'express';

const router = Router();

router.get('/articles', (req: Request, res: Response) => {
  res.json([]);
});

router.post('/articles', (req: Request, res: Response) => {
  res.json({});
});

export default router;
