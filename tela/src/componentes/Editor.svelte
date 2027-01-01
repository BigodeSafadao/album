<script>
  // Edição básica. Tudo é calculado pelo app na prévia, e de novo na foto inteira ao salvar — sempre numa cópia.
  import { onDestroy, onMount, untrack } from "svelte";
  import Icone from "./Icone.svelte";
  import { miniatura, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram } from "../lib/estado.svelte.js";

  const e0 = app.editor;
  const PADRAO = { girar: 0, espelhar: false, endireitar: 0, corte: null, melhorar: 0, filtro: "", brilho: 0, contraste: 0, sombras: 0, luzes: 0, saturacao: 0, calor: 0, nitidez: 0 };
  let a = $state({ ...PADRAO }), aba = $state("ajustar"), url = $state(""), esperando = $state(true), salvando = $state(false), vendoOriginal = $state(false);
  let prop = $state(""), img = $state(null), palco;
  const BARRAS = [["brilho", "Brilho"], ["contraste", "Contraste"], ["sombras", "Sombras"], ["luzes", "Luzes"], ["saturacao", "Cor"], ["calor", "Calor"], ["nitidez", "Nitidez"]];
  const FILTROS = [["", "Nenhum"], ["vivo", "Vivo"], ["suave", "Suave"], ["pb", "Preto e branco"], ["sepia", "Sépia"]];
  const PROPORCOES = [["", "Livre"], ["1", "Quadrado"], ["1.3333", "4:3"], ["0.75", "3:4"], ["1.7778", "16:9"], ["0.5625", "9:16"]];
  const mudou = $derived(JSON.stringify(a) !== JSON.stringify(PADRAO));

  // ------------------------------------------------------------------ prévia
  let andando = false, denovo = false, fechado = false;
  async function previa() {
    if (andando) { denovo = true; return; }
    andando = true; esperando = true;
    try {
      const r = await fetch(`/api/midias/${e0.id}/editar`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ajustes: a, previa: true, cortar: aba !== "cortar" }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Não deu para abrir a foto.");
      const nova = URL.createObjectURL(await r.blob());
      if (fechado) { URL.revokeObjectURL(nova); return; }
      const velha = url; url = nova;
      if (velha) setTimeout(() => URL.revokeObjectURL(velha), 500);
    } catch (e) { avisar(e.message, { ms: 6000 }); if (!url) app.editor = null; }
    andando = false;
    if (denovo) { denovo = false; previa(); } else esperando = false;
  }
  $effect(() => { JSON.stringify([a.girar, a.espelhar, a.endireitar, a.melhorar, a.filtro, ...BARRAS.map(([k]) => a[k])]); aba; untrack(previa); });
  onMount(() => window.addEventListener("keydown", tecla, true));
  onDestroy(() => { fechado = true; window.removeEventListener("keydown", tecla, true); if (url) URL.revokeObjectURL(url); });
  function tecla(e) {
    e.stopPropagation();
    if (e.key === "Escape" && !app.dialogo) { e.preventDefault(); sair(); }
    if (e.key === "Enter" && e.ctrlKey && mudou) { e.preventDefault(); salvar(); }
  }
  function sair() {
    if (!mudou || salvando) { if (!salvando) app.editor = null; return; }
    app.dialogo = { tipo: "confirmar", titulo: "Sair sem salvar?", texto: "Os ajustes desta foto serão perdidos. A foto original continua igual.", botao: "Sair", aoConfirmar: () => { app.editor = null; } };
  }

  // ------------------------------------------------------------------ cortar
  let ret = $state({ x: 0, y: 0, w: 1, h: 1 }), puxando = null;
  const medidas = () => (img ? { w: img.clientWidth, h: img.clientHeight } : { w: 1, h: 1 });
  const guardar = () => { a.corte = ret.w > 0.995 && ret.h > 0.995 ? null : [ret.x, ret.y, ret.w, ret.h]; };
  function aplicarProporcao(p) {
    prop = p;
    if (!p) return;
    const m = medidas(), r = +p * m.h / m.w;             // proporção em frações da foto
    let w = 1, h = 1 / r;
    if (h > 1) { h = 1; w = r; }
    ret = { x: (1 - w) / 2, y: (1 - h) / 2, w, h };
    guardar();
  }
  function recomecarCorte() { ret = { x: 0, y: 0, w: 1, h: 1 }; prop = ""; a.corte = null; }
  function pegar(e, canto) {
    e.preventDefault(); e.stopPropagation();
    puxando = { canto, x: e.clientX, y: e.clientY, r: { ...ret } };
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function puxar(e) {
    if (!puxando) return;
    const m = medidas(), dx = (e.clientX - puxando.x) / m.w, dy = (e.clientY - puxando.y) / m.h, r = puxando.r, c = puxando.canto;
    const lim = (v, a, b) => Math.min(b, Math.max(a, v)), MIN = 0.05;
    if (c === "meio") { ret = { ...r, x: lim(r.x + dx, 0, 1 - r.w), y: lim(r.y + dy, 0, 1 - r.h) }; return; }
    let x0 = r.x, y0 = r.y, x1 = r.x + r.w, y1 = r.y + r.h;
    if (c.includes("o")) x0 = lim(x0 + dx, 0, x1 - MIN);
    if (c.includes("l")) x1 = lim(x1 + dx, x0 + MIN, 1);
    if (c.includes("n")) y0 = lim(y0 + dy, 0, y1 - MIN);
    if (c.includes("s")) y1 = lim(y1 + dy, y0 + MIN, 1);
    if (prop) {
      const k = +prop * m.h / m.w;
      let w = x1 - x0, h = w / k;
      const maxH = c.includes("n") ? y1 : 1 - y0;
      if (h > maxH) { h = maxH; w = h * k; }
      if (c.includes("o")) x0 = x1 - w; else x1 = x0 + w;
      if (c.includes("n")) y0 = y1 - h; else y1 = y0 + h;
    }
    ret = { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
  }
  function largar() { if (puxando) { puxando = null; guardar(); } }
  function girar() { a.girar = (a.girar + 90) % 360; recomecarCorte(); }

  async function salvar() {
    salvando = true;
    try {
      const r = await post(`/api/midias/${e0.id}/editar`, { ajustes: a, previa: false });
      app.editor = null;
      setTimeout(dadosMudaram, 4000);
      avisar(`Cópia salva em ${r.pasta}${r.no_app ? " — aparece na linha do tempo em instantes" : ""}`,
        { ms: 9000, rotulo: "Abrir pasta", acao: () => post("/api/criacoes/mostrar") });
    } catch (e) { avisar(e.message, { ms: 7000 }); salvando = false; }
  }
</script>

<div class="editor" role="dialog" aria-modal="true" aria-label="Editar foto">
  <header>
    <button class="icone" title="Sair (Esc)" onclick={sair}><Icone nome="fechar" /></button>
    <b>Editar</b><span class="meta">{e0.nome || ""} · a original não muda</span>
    <span style="flex:1"></span>
    <button class="btn sec" onpointerdown={() => (vendoOriginal = true)} onpointerup={() => (vendoOriginal = false)} onpointerleave={() => (vendoOriginal = false)}>Segure para ver a original</button>
    <button class="btn sec" disabled={!mudou || salvando} onclick={() => { a = { ...PADRAO }; recomecarCorte(); }}>Desfazer tudo</button>
    <button class="btn" disabled={!mudou || salvando} onclick={salvar}>{salvando ? "Salvando…" : "Salvar cópia"}</button>
  </header>
  <div class="palco-editor" bind:this={palco}>
    {#if vendoOriginal}<img src={miniatura(e0.id, "p")} alt="Original" />
    {:else if url}
      <div class="moldura">
        <img src={url} alt="Prévia" bind:this={img} draggable="false" />
        {#if aba === "cortar"}
          <div class="corte" role="presentation" style="left:{ret.x * 100}%;top:{ret.y * 100}%;width:{ret.w * 100}%;height:{ret.h * 100}%"
               onpointerdown={(e) => pegar(e, "meio")} onpointermove={puxar} onpointerup={largar} onpointercancel={largar}>
            <i class="v1"></i><i class="v2"></i><i class="h1"></i><i class="h2"></i>
            {#each ["no", "nl", "so", "sl"] as c}
              <span class="alca {c}" role="presentation" onpointerdown={(e) => pegar(e, c)} onpointermove={(e) => { e.stopPropagation(); puxar(e); }} onpointerup={largar} onpointercancel={largar}></span>
            {/each}
          </div>
        {/if}
      </div>
    {/if}
    {#if esperando}<span class="giro"></span>{/if}
  </div>
  <aside>
    <div class="abas">
      <button class:ativa={aba === "ajustar"} onclick={() => (aba = "ajustar")}><Icone nome="ajustes" tamanho={18} />Ajustar</button>
      <button class:ativa={aba === "cortar"} onclick={() => (aba = "cortar")}><Icone nome="cortar" tamanho={18} />Cortar e girar</button>
    </div>
    {#if aba === "ajustar"}
      <button class="btn melhorar" class:sec={!a.melhorar} onclick={() => (a.melhorar = a.melhorar ? 0 : 1)}><Icone nome="ia" tamanho={20} />{a.melhorar ? "Melhorada" : "Melhorar"}</button>
      <p class="meta">Corrige luz, cor, granulado e nitidez de uma vez.</p>
      {#if a.melhorar}<label class="barra-ajuste">Força<input type="range" min="0.1" max="1" step="0.05" bind:value={a.melhorar} /><output>{Math.round(a.melhorar * 100)}</output></label>{/if}
      <div class="chips-filtro">{#each FILTROS as [v, n]}<button class:ativa={a.filtro === v} onclick={() => (a.filtro = v)}>{n}</button>{/each}</div>
      {#each BARRAS as [k, n]}
        <label class="barra-ajuste" title="Duplo clique volta para zero">{n}<input type="range" min="-100" max="100" bind:value={a[k]} ondblclick={() => (a[k] = 0)} /><output>{a[k]}</output></label>
      {/each}
    {:else}
      <div class="chips-filtro">
        <button onclick={girar}><Icone nome="girarDireita" tamanho={18} />Girar</button>
        <button class:ativa={a.espelhar} onclick={() => { a.espelhar = !a.espelhar; recomecarCorte(); }}><Icone nome="espelhar" tamanho={18} />Espelhar</button>
      </div>
      <label class="barra-ajuste" title="Duplo clique volta para zero">Endireitar<input type="range" min="-20" max="20" step="0.5" bind:value={a.endireitar} ondblclick={() => (a.endireitar = 0)} /><output>{a.endireitar}°</output></label>
      <div class="chips-filtro">{#each PROPORCOES as [v, n]}<button class:ativa={prop === v} onclick={() => aplicarProporcao(v)}>{n}</button>{/each}</div>
      <p class="meta">Arraste os cantos ou o meio do quadro.</p>
      <button class="btn sec" disabled={!a.corte} onclick={recomecarCorte}>Foto inteira</button>
    {/if}
  </aside>
</div>
