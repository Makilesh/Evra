import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { WelcomeWindow } from "./components/WelcomeWindow";
import "./index.css";
import { applyTheme, initialTheme } from "./theme";
import { initialWindow } from "./windowKind";

applyTheme(initialTheme());

// On first run Python opens the welcome window (`#window=welcome`) instead of the app; its end
// opens the app's window, which loads this same page without it.
const kind = initialWindow();
document.documentElement.dataset.window = kind;
const Page = kind === "welcome" ? WelcomeWindow : App;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Page />
  </StrictMode>,
);
