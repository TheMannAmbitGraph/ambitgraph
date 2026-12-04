import express, { Router as ExpressRouter } from 'express';

const api = ExpressRouter();

api.put('/user', function (req, res) {
  res.json({});
});

const notARouter = SomethingElse();
notARouter.get('/never', function (req, res) {});
