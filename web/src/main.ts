import "./style.css";
import { applicationTitle } from "./app";
import { Dashboard } from "./components/dashboard";

const app = document.querySelector<HTMLElement>("#app");

if (app === null) {
  throw new Error("Application root element was not found");
}

app.setAttribute("aria-label", applicationTitle());
new Dashboard(app);
