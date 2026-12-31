<script>
  // Pôr um marcador (etiqueta) em uma ou várias fotos: escolher um que já existe ou criar.
  import { onMount } from "svelte";
  import { api, post, miniatura } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";
  import Icone from "./Icone.svelte";

  const d = app.dialogo;   // { tipo: "marcador", ids, aoTerminar }
  let marcadores = $state([]);
  let nome = $state("");
  onMount(async () => { try { marcadores = await api("/api/marcadores"); } catch (e) { avisar(e.message); } });
  let filtrados = $derived(marcadores.filter((m) => m.nome.toLowerCase().includes(nome.trim().toLowerCase())));
  let existe = $derived(marcadores.some((m) => m.nome.toLowerCase() === nome.trim().toLowerCase()));

  async function marcar(n) {
    try {
      const r = await post("/api/marcadores", { ids: d.ids, nome: n });
      app.dialogo = null;
      d.aoTerminar && d.aoTerminar();
      dadosMudaram();
      avisar(`Marcador “${n.trim()}” em ${numero(d.ids.length)} item(ns)`, { rotulo: "Abrir", acao: () => ir("marcador/" + r.id) });
    } catch (e) { avisar(e.message); }
  }
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.dialogo = null; }}>
  <div class="modal" style="width:min(460px,92vw)" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>Adicionar marcador</h3><div class="caminho">{numero(d.ids.length)} item(ns) · ex.: Praia, Família, Documentos</div></div>
    <form style="display:flex;gap:8px;padding:8px 22px" onsubmit={(e) => { e.preventDefault(); if (nome.trim()) marcar(nome); }}>
      <!-- svelte-ignore a11y_autofocus -->
      <input class="campo" placeholder="Nome do marcador" bind:value={nome} autofocus />
      <button class="btn" type="submit" disabled={!nome.trim()}>{existe ? "Usar" : "Criar"}</button>
    </form>
    <div class="lista-albuns">
      {#each filtrados as m (m.id)}
        <button onclick={() => marcar(m.nome)}>
          <span class="mini" style={m.capa_id ? `background-image:url(${miniatura(m.capa_id)})` : ""}>{#if !m.capa_id}<Icone nome="marcador" />{/if}</span>
          <span><div>{m.nome}</div><div class="meta">{numero(m.quantidade)} item(ns)</div></span>
        </button>
      {/each}
    </div>
    <div class="m-rodape"><button class="btn sec" onclick={() => (app.dialogo = null)}>Cancelar</button></div>
  </div>
</div>
