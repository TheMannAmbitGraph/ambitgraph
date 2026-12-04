const { Router } = require('express');
const { Router: Alias } = require('express');

const one = Router();
const two = Alias();

one.delete('/one', function (req, res) {});
two.patch('/two', function (req, res) {});
