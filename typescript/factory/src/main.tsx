import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Follow } from "./Follow";
import "./legacy.css";
import "@shelf/ui-kit/src/tokens.css";
import "@shelf/ui-kit/src/kit.css";
import { must } from "@shelf/ui-contract/must";

const follow = new URLSearchParams(location.search).has("follow");
createRoot(must(document.getElementById("root"))).render(follow ? <Follow /> : <App />);
