const express = require("express");
const app = express();
const adminRouter = express.Router();
const publicRouter = express.Router();

app.use("/admin", adminRouter);
app.use(dynamicPrefix, publicRouter);
app.use("/external", externalRouter);
app.use("/mw", function (req, res, next) {
  next();
});
