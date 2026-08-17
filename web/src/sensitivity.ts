import "./style.css";
import { SensitivityDashboard } from "./components/sensitivity_dashboard";

const app = document.querySelector<HTMLElement>("#app");
if (app === null) throw new Error("Application root element was not found");
new SensitivityDashboard(app);
