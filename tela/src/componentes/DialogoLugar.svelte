<script>
  // "Onde foi?": escolhe a cidade (funciona sem internet), um endereço (com internet) ou um ponto no mapa.
  import { onDestroy, onMount } from "svelte";
  import { api, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { criarMapa, pinoDeEscolha } from "../lib/mapa.js";
  import { numero } from "../lib/util.js";

  const d = app.dialogo;               // { ids, lugar?, temGps?, aoTerminar }
  let caixa, campo, mapa, por, texto = $state(""), achados = $state([]), ponto = $state(null), salvando = $state(false), procurando = $state(false);
  onMount(() => {
    mapa = criarMapa(caixa); por = pinoDeEscolha(mapa);
    mapa.on("click", (e) => { const p = e.latlng.wrap(); escolher(p.lat, p.lng, "", false); });
    if (d.lugar && !d.lugar.sem) { escolher(d.lugar.lat, d.lugar.lon, d.lugar.nome, true); }
    else api("/api/lugares").then((r) => { if (mapa && !ponto && r.pontos.length) mapa.fitBounds(r.pontos.map((p) => [p[1], p[2]]), { maxZoom: 11 }); }).catch(() => {});
    setTimeout(() => mapa && mapa.invalidateSize(), 60);
    setTimeout(() => campo && campo.focus(), 80);
  });
  onDestroy(() => { clearTimeout(relogio); mapa && mapa.remove(); mapa = null; });
  function escolher(lat, lon, nome, mover) {
    ponto = { lat, lon, nome };
    por(lat, lon, (a, b) => { ponto = { lat: a, lon: b, nome: "" }; });
    if (mover) mapa.setView([lat, lon], Math.max(13, mapa.getZoom()));
  }
  let relogio, vez = 0;
  function digitou() {
    clearTimeout(relogio);
    relogio = setTimeout(async () => {
      const minha = ++vez;
      try { const r = await api(`/api/lugares/procurar?q=${encodeURIComponent(texto)}`); if (minha === vez) achados = r.lugares; } catch (e) {}
    }, 150);
  }
  async function naInternet(e) {
    e.preventDefault();
    if (texto.trim().length < 2) return;
    clearTimeout(relogio); procurando = true;
    const minha = ++vez;
    try {
      const r = await api(`/api/lugares/procurar?internet=true&q=${encodeURIComponent(texto)}`);
      if (minha === vez) { achados = r.lugares; if (!achados.length) avisar("Não achei esse lugar. Clique no mapa para marcar."); }
    } catch (x) { avisar(x.message); }
    procurando = false;
  }
  async function salvar(modo) {
    salvando = true;
    try {
      const r = await post("/api/midias/lugar", { ids: d.ids, modo, lat: ponto && ponto.lat, lon: ponto && ponto.lon });
      app.dialogo = null;
      d.aoTerminar && d.aoTerminar();
      dadosMudaram();
      const nome = r.lugar && !r.lugar.sem ? r.lugar.nome : null;
      avisar(modo === "sem" ? "Sem lugar" : modo === "automatico" ? "Voltou ao automático" : `${nome || "Lugar"} (${numero(r.alteradas)})`);
    } catch (e) { avisar(e.message); salvando = false; }
  }
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.dialogo = null; }}>
  <div class="modal dialogo-lugar" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>Onde foi?</h3>
      <div class="caminho">{d.ids.length === 1 ? "1 item" : `${numero(d.ids.length)} itens`} · o arquivo no HD não é alterado</div></div>
    <form class="procura-lugar" onsubmit={naInternet}>
      <input class="campo" placeholder="Cidade, ou endereço e Enter" bind:value={texto} oninput={digitou} bind:this={campo} />
      <button class="btn sec" type="submit" disabled={procurando}>{procurando ? "Procurando…" : "Procurar na internet"}</button>
    </form>
    {#if achados.length}
      <div class="achados-lugar">
        {#each achados as a}<button onclick={() => { escolher(a.lat, a.lon, a.nome, true); achados = []; }}>{a.nome}</button>{/each}
      </div>
    {/if}
    <div class="caixa-mapa" bind:this={caixa}></div>
    <div class="m-rodape">
      <span class="meta" style="flex:1;align-self:center">{ponto ? ponto.nome || "Ponto marcado no mapa" : "Escolha na lista ou clique no mapa"}</span>
      {#if d.ids.length > 1 || (d.lugar && d.lugar.origem === "voce")}<button class="btn sec" disabled={salvando} onclick={() => salvar("automatico")}>Automático</button>{/if}
      <button class="btn sec" disabled={salvando} title="Estas fotos não têm um lugar (ex.: prints)" onclick={() => salvar("sem")}>Sem lugar</button>
      <button class="btn sec" onclick={() => (app.dialogo = null)}>Cancelar</button>
      <button class="btn" disabled={!ponto || salvando} onclick={() => salvar("definir")}>Salvar</button>
    </div>
  </div>
</div>
