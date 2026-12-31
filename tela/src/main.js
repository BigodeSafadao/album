import { mount } from "svelte";
import App from "./App.svelte";
import { ligarDicas } from "./lib/dicas.js";
import { app } from "./lib/estado.svelte.js";
import "./estilo.css";

window.AppFotos = { app };
ligarDicas();   // para diagnóstico (e para os testes da tela)

export default mount(App, { target: document.body });
