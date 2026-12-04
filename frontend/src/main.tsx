import "@fontsource-variable/inter/wght.css";
import "@fontsource-variable/plus-jakarta-sans/wght.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./global.css";

const raiz = document.getElementById("root");
if (!raiz) throw new Error("Elemento raiz da aplicação não encontrado.");

createRoot(raiz).render(
	<StrictMode>
		<App />
	</StrictMode>,
);
