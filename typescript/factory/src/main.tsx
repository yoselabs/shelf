import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Follow } from "./Follow";
import "./theme.css";
import { must } from "@shelf/ui-contract/must";

const follow = new URLSearchParams(location.search).has("follow");
createRoot(must(document.getElementById("root"))).render(follow ? <Follow /> : <App />);
