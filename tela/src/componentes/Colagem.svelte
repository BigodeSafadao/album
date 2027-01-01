<script>
  // Colagem com 2 a 20 fotos. O app monta (sem cortar rostos, quando dá) e salva um JPEG novo.
  import { onDestroy, onMount, untrack } from "svelte";
  import Icone from "./Icone.svelte";
  import { miniatura, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram } from "../lib/estado.svelte.js";

  const c0 = app.colagem;
  let ids = $state([...c0.ids]), modelo = $state("mosaico"), formato = $state("quadrado"), borda = $state(1.2), cantos = $state(0), fundo = $state("#ffffff");
  let url = $state(""), esperando = $state(true), salvando = $state(false), pego = $state(null);
  const MODELOS = [["mosaico", "Mosaico"], ["grade", "Grade"], ["destaque", "Destaque"]];
  const FORMATOS = [["quadrado", "Quadrado"], ["retrato", "Retrato 4:5"], ["story", "Story 9:16"], ["paisagem", "Paisagem 4:3"], ["tela", "Tela 16:9"]];
  const CORES = ["#ffffff", "#000000", "#f4ece1", "#dfe7ef", "#2b3a4a"];
  const corpo = (previa) => ({ ids: $state.snapshot(ids), modelo, formato, borda, cantos, fundo, previa });

  let andando = false, denovo = false, fechado = false;
  async function previa() {
    if (andando) { denovo = true; return; }
    andando = true; esperando = true;
    try {
      const r = await fetch("/api/colagem", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo(true)) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Não deu para montar a colagem.");
      const usadas = (r.headers.get("X-Fotos") || "").split(",").map(Number);      // vídeos ficam de fora
      if (ids.some((i) => !usadas.includes(i))) ids = ids.filter((i) => usadas.includes(i));
      const nova = URL.createObjectURL(await r.blob());
      if (fechado) { URL.revokeObjectURL(nova); return; }
      const velha = url; url = nova;
      if (velha) setTimeout(() => URL.revokeObjectURL(velha), 500);
    } catch (e) { avisar(e.message, { ms: 6000 }); if (!url) app.colagem = null; }
    andando = false;
    if (denovo) { denovo = false; previa(); } else esperando = false;
  }
  $effect(() => { JSON.stringify(corpo(true)); untrack(previa); });
  const tecla = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); app.colagem = null; } };
  onMount(() => window.addEventListener("keydown", tecla, true));
  onDestroy(() => { fechado = true; window.removeEventListener("keydown", tecla, true); if (url) URL.revokeObjectURL(url); });

  // Clique em duas miniaturas: elas trocam de lugar.
  function tocar(i) {
    if (pego == null) { pego = i; return; }
    if (pego !== i) { const n = [...ids]; [n[pego], n[i]] = [n[i], n[pego]]; ids = n; }
    pego = null;
  }
  function misturar() {
    const n = [...ids];
    for (let i = n.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [n[i], n[j]] = [n[j], n[i]]; }
    ids = n; pego = null;
  }
  async function salvar() {
    salvando = true;
    try {
      const r = await post("/api/colagem", corpo(false));
      app.colagem = null;
      c0.aoTerminar && c0.aoTerminar();
      setTimeout(dadosMudaram, 4000);
      avisar(`Colagem salva em ${r.pasta}${r.no_app ? " — aparece na linha do tempo em instantes" : ""}`,
        { ms: 9000, rotulo: "Abrir pasta", acao: () => post("/api/criacoes/mostrar") });
    } catch (e) { avisar(e.message, { ms: 7000 }); salvando = false; }
  }
</script>

<div class="editor" role="dialog" aria-modal="true" aria-label="Colagem">
  <header>
    <button class="icone" title="Sair (Esc)" onclick={() => (app.colagem = null)}><Icone nome="fechar" /></button>
    <b>Colagem</b><span class="meta">{ids.length} fotos</span>
    <span style="flex:1"></span>
    <button class="btn" disabled={salvando || !url} onclick={salvar}>{salvando ? "Salvando…" : "Salvar"}</button>
  </header>
  <div class="palco-editor">{#if url}<img src={url} alt="Prévia da colagem" />{/if}{#if esperando}<span class="giro"></span>{/if}</div>
  <aside>
    <h4>Modelo</h4>
    <div class="chips-filtro">{#each MODELOS as [v, n]}<button class:ativa={modelo === v} onclick={() => (modelo = v)}>{n}</button>{/each}
      <button onclick={misturar}>Misturar</button></div>
    <h4>Formato</h4>
    <div class="chips-filtro">{#each FORMATOS as [v, n]}<button class:ativa={formato === v} onclick={() => (formato = v)}>{n}</button>{/each}</div>
    <label class="barra-ajuste">Espaço<input type="range" min="0" max="6" step="0.2" bind:value={borda} /><output>{borda}</output></label>
    <label class="barra-ajuste">Cantos<input type="range" min="0" max="30" bind:value={cantos} /><output>{cantos}</output></label>
    <h4>Fundo</h4>
    <div class="cores">{#each CORES as c}<button title={c} class:ativa={fundo === c} style="background:{c}" onclick={() => (fundo = c)}></button>{/each}
      <input type="color" title="Outra cor" bind:value={fundo} /></div>
    <h4>Ordem <span class="meta">{pego == null ? "clique em duas para trocar de lugar" : "agora clique na outra"}</span></h4>
    <div class="ordem">{#each ids as id, i (id)}<button class:ativa={pego === i} onclick={() => tocar(i)}><img src={miniatura(id)} alt="" /></button>{/each}</div>
  </aside>
</div>
