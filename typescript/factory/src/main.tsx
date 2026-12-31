import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Follow } from "./Follow";
import { Gallery } from "./Gallery";
import "./legacy.css";
import "@shelf/ui-kit/src/tokens.css";
import "@shelf/ui-kit/src/kit.css";
import { must } from "@shelf/ui-contract/must";

const asked = new URLSearchParams(location.search);
const screen = () => {
  if (asked.has("kit")) {
    return <Gallery />;
  }
  return asked.has("follow") ? <Follow /> : <App />;
};
createRoot(must(document.getElementById("root"))).render(screen());
