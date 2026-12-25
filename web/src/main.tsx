import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/shantell-sans/latin-400.css";
import "@fontsource/shantell-sans/latin-700.css";
import App from "./App";
import "./styles.css";

const root = createRoot(document.getElementById("root")!);
const start = () => root.render(<StrictMode><App /></StrictMode>);

// The chart measures its cards, so wait for the drawing font to load first.
Promise.all(["400", "700"].map((weight) => document.fonts.load(`${weight} 16px "Shantell Sans"`))).then(start, start);
