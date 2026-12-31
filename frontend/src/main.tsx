import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { AuthGate } from "./components/AuthGate";
import "./styles.css";
import "./components.css";
import "./features.css";
import "./ui.css";
import "./pages.css";
import "./studio.css";
import "./chat.css";
import "./memory.css";
import "./theme.css";
import "./system.css";
import "./layout.css";
import "./controls.css";
import "./github.css";
import "./specs.css";
import "./integrations.css";
import "./patina.css";

const root = document.getElementById("root");
if (!root) throw new Error("Missing #root element");

createRoot(root).render(
  <StrictMode>
    <AuthGate>
      <App />
    </AuthGate>
  </StrictMode>,
);
