import "./style.css";
import { applicationTitle } from "./app";

const app = document.querySelector<HTMLElement>("#app");

if (app === null) {
  throw new Error("Application root element was not found");
}

app.textContent = applicationTitle();
