<script>
  // Ensinar item: as fotos escolhidas viram exemplos de "Minha moto", "Meu Gol"...
  import { onMount } from "svelte";
  import Icone from "./Icone.svelte";
  import { api, miniatura, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  const d = app.dialogo;   // { tipo: "item", ids, aoTerminar }
  let itens = $state([]), nome = $state("");
  onMount(async () => { try { itens = (await api("/api/itens")).itens; } catch (e) { avisar(e.message); } });
  let filtrados = $derived(itens.filter((i) => i.nome.toLowerCase().includes(nome.trim().toLowerCase())));
  let existe = $derived(itens.some((i) => i.nome.toLowerCase() === nome.trim().toLowerCase()));
  async function ensinar(n) {
    try {
      const r = await post("/api/itens", { nome: n, ids: d.ids });
      app.dialogo = null;
      d.aoTerminar && d.aoTerminar();
      dadosMudaram(); ir("item/" + r.id);
    } catch (e) { avisar(e.message); }
  }
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.dialogo = null; }}>
  <div class="modal" style="width:min(460px,92vw)" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>Ensinar item</h3>
      <div class="caminho">{numero(d.ids.length)} foto(s) como exemplo. Com 5 a 10 fotos, de ângulos diferentes, o app acerta mais.</div></div>
    <form style="display:flex;gap:8px;padding:8px 22px" onsubmit={(e) => { e.preventDefault(); if (nome.trim()) ensinar(nome); }}>
      <!-- svelte-ignore a11y_autofocus -->
      <input class="campo" placeholder="Nome (ex.: Minha moto)" maxlength="60" bind:value={nome} autofocus />
      <button class="btn" type="submit" disabled={!nome.trim()}>{existe ? "Adicionar" : "Criar"}</button>
    </form>
    <div class="lista-albuns">
      {#each filtrados as i (i.id)}
        <button onclick={() => ensinar(i.nome)}>
          <span class="mini" style={i.capa ? `background-image:url(${miniatura(i.capa)})` : ""}>{#if !i.capa}<Icone nome="ia" />{/if}</span>
          <span><div>{i.nome}</div><div class="meta">{numero(i.fotos)} foto(s)</div></span>
        </button>
      {/each}
    </div>
    <div class="m-rodape"><button class="btn sec" onclick={() => (app.dialogo = null)}>Cancelar</button></div>
  </div>
</div>
