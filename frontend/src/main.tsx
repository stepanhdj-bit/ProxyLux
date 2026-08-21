import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { applyTheme, tg } from "./telegram";
import "./styles.css";

applyTheme();

const app = tg();
if (app) {
  app.ready();
  app.expand();
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
