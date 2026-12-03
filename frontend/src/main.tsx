import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles/theme.css";
import "./styles/components.css";

const rootEl = document.getElementById("root");
if (!rootEl) {
  throw new Error("Root mount element '#root' was not found.");
}

createRoot(rootEl).render(
  <StrictMode>
    <App />
  </StrictMode>
);
