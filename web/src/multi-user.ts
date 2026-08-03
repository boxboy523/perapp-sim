import "./style.css";
import { MultiUserDashboard } from "./components/multi_user_dashboard";

const app = document.querySelector<HTMLElement>("#app");
if (app === null) throw new Error("Application root element was not found");
new MultiUserDashboard(app);
