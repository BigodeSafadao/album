<script>
  // Pasta sua, dentro da Pasta trancada: criar, mudar o nome ou a frase, ou pôr nela o que está selecionado.
  import { onMount } from "svelte";
  import { api, miniatura, patch, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";
  import Icone from "./Icone.svelte";

  const d = app.dialogo;   // { ids, aoTerminar } ou { pasta: {id, nome, frase} } ou { aoCriar(pasta), frase }
  const ids = d.ids || [];
  let pastas = $state([]), nome = $state(d.pasta ? d.pasta.nome : d.frase || ""), frase = $state(d.pasta ? d.pasta.frase || "" : d.frase || ""), erro = $state(""), ocupado = $state(false);
  onMount(async () => { if (ids.length) try { pastas = await api("/api/trancada/minhas"); } catch (e) { erro = e.message; } });
  const fechar = () => (app.dialogo = null);

  async function fazer(f) {
    erro = ""; ocupado = true;
    try { await f(); fechar(); d.aoTerminar && d.aoTerminar(); dadosMudaram(); } catch (e) { erro = e.message; }
    ocupado = false;
  }
  const por = (p) => fazer(async () => { await post(`/api/trancada/pastas/${p.id}/itens`, { ids, sim: true }); avisar(`${numero(ids.length)} em “${p.nome}”`); });
  const salvar = () => fazer(async () => {
    if (d.pasta) return patch(`/api/trancada/pastas/${d.pasta.id}`, { nome, frase });
    const p = await post("/api/trancada/pastas", { nome, frase, ids });
    if (ids.length) avisar(`${numero(ids.length)} em “${p.nome}”`);
    d.aoCriar && d.aoCriar(p);
  });
</script>

<svelte:window onkeydown={(e) => { if (e.key === "Escape") fechar(); }} />
<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) fechar(); }}>
  <div class="modal" style="width:min(480px,92vw)" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>{d.pasta ? "Editar a pasta" : ids.length ? "Pôr numa pasta" : "Nova pasta"}</h3>
      {#if ids.length}<div class="caminho">{numero(ids.length)} {ids.length === 1 ? "item" : "itens"}</div>{/if}</div>
    {#if pastas.length}
      <div class="lista-albuns">
        {#each pastas as p (p.id)}
          <button disabled={ocupado} onclick={() => por(p)}>
            <span class="mini" style={p.capa ? `background-image:url(${miniatura(p.capa)})` : ""}>{#if !p.capa}<Icone nome="pasta" />{/if}</span>
            <span><div>{p.nome}</div><div class="meta">{numero(p.n)} {p.n === 1 ? "item" : "itens"}</div></span>
          </button>
        {/each}
      </div>
    {/if}
    <form onsubmit={(e) => { e.preventDefault(); if (nome.trim()) salvar(); }}>
      <label>{pastas.length ? "Ou crie uma nova" : "Nome da pasta"}
        <!-- svelte-ignore a11y_autofocus -->
        <input class="campo" bind:value={nome} maxlength="60" autocomplete="off" autofocus /></label>
      <label>O que a IA deve procurar (se quiser)
        <input class="campo" bind:value={frase} maxlength="200" autocomplete="off" placeholder="Ex.: na praia, cabelo vermelho, preto e branco" /></label>
      <p class="meta">Com isso escrito, a IA enche a pasta sozinha, inclusive com o que entrar depois. Ela erra: se algo não for dali, selecione e clique em “Não é daqui”.</p>
      {#if erro}<div class="erro">{erro}</div>{/if}
      <div class="acoes-pt"><button class="btn sec" type="button" onclick={fechar}>Cancelar</button>
        <button class="btn" type="submit" disabled={ocupado || !nome.trim()}>{d.pasta ? "Salvar" : "Criar pasta"}</button></div>
    </form>
  </div>
</div>

<style>
  form { display: flex; flex-direction: column; gap: 14px; padding: 10px 24px 20px; }
  label { display: flex; flex-direction: column; gap: 6px; font-size: 14px; }
  p { margin: -4px 0 0; line-height: 1.45; }
  .erro { color: var(--perigo, #f28b82); font-size: 14px; }
  .acoes-pt { display: flex; justify-content: flex-end; gap: 8px; }
</style>
