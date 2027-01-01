<script>
  // Mapa e lugares: as fotos no mapa e a lista das cidades. Sem internet, a lista e os pedaços já vistos continuam.
  import { onDestroy, onMount } from "svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura, post } from "../lib/api.js";
  import { app, avisar, ir } from "../lib/estado.svelte.js";
  import { camadaDeFotos, criarMapa } from "../lib/mapa.js";
  import { numero } from "../lib/util.js";

  let caixa, mapa, camada;
  let d = $state(null), filtro = $state("");
  const visiveis = $derived(d ? d.cidades.filter((c) => (c.nome + " " + (c.estado || "") + " " + (c.pais || "")).toLowerCase().includes(filtro.trim().toLowerCase())) : []);
  const com = $derived(d ? d.pontos.length : 0);

  function guardarVista() {
    try { const c = mapa.getCenter(); sessionStorage.setItem("mapa.vista", JSON.stringify([c.lat, c.lng, mapa.getZoom()])); } catch (e) {}
  }
  function abrirArea(fotos, b) {
    const f = 0.00002;
    ir("lugar/" + encodeURIComponent(`area:${b.getSouth() - f},${b.getWest() - f},${b.getNorth() + f},${b.getEast() + f}`));
  }
  async function carregar(primeira) {
    try { d = await api("/api/lugares"); } catch (e) { avisar(e.message); return; }
    if (!mapa) return;
    if (camada) camada.trocar(d.pontos); else camada = camadaDeFotos(mapa, d.pontos, abrirArea);
    if (!primeira) return;
    let vista = null;
    try { vista = JSON.parse(sessionStorage.getItem("mapa.vista")); } catch (e) {}
    if (app.irNoMapa) { mapa.setView([app.irNoMapa.lat, app.irNoMapa.lon], 16); app.irNoMapa = null; }
    else if (vista) mapa.setView([vista[0], vista[1]], vista[2]);
    else if (d.pontos.length) mapa.fitBounds(d.pontos.map((p) => [p[1], p[2]]), { padding: [70, 70], maxZoom: 14 });
  }
  onMount(() => { mapa = criarMapa(caixa); carregar(true); mapa.on("moveend", guardarVista); });
  onDestroy(() => { if (mapa) { mapa.remove(); mapa = null; } });
  let visto = app.versaoDados;
  $effect(() => { if (app.versaoDados !== visto) { visto = app.versaoDados; carregar(false); } });

  async function trocarInternet(e) {
    try { d.online = (await post("/api/lugares/online", { ligado: e.currentTarget.checked })).online; } catch (x) { avisar(x.message); }
  }
  const mostrarNoMapa = (c) => mapa && mapa.setView([c.lat, c.lon], 13);
</script>

<div class="tela-mapa">
  <aside class="lista-lugares">
    <h1>Mapa e lugares</h1>
    {#if d}
      <p class="meta">{numero(com)} de {numero(d.total)} fotos e vídeos têm lugar: {numero(d.origens.foto)} pelo GPS{d.origens.perto ? `, ${numero(d.origens.perto)} deduzidos pelo horário` : ""}{d.origens.voce ? `, ${numero(d.origens.voce)} marcados por você` : ""}.</p>
      <p class="meta">Para pôr as outras no mapa: selecione as fotos e clique em <Icone nome="mapa" tamanho={15} /> <b>Dizer onde foi</b>.</p>
      {#if d.cidades.length > 8}<input class="campo" placeholder="Procurar cidade" bind:value={filtro} />{/if}
      <div class="cidades">
        {#each visiveis as c (c.fonte)}
          <div class="cidade">
            <a href="#/lugar/{encodeURIComponent(c.fonte)}"><img src={miniatura(c.capa)} alt="" loading="lazy" />
              <span><b>{c.nome}</b><small>{[c.estado, c.pais === "Brasil" ? "" : c.pais].filter(Boolean).join(", ")} · {numero(c.fotos)} {c.fotos === 1 ? "item" : "itens"}</small></span></a>
            <button class="icone pequeno" title="Mostrar no mapa" onclick={() => mostrarNoMapa(c)}><Icone nome="mapa" tamanho={18} /></button>
          </div>
        {/each}
        {#if !d.cidades.length}<p class="meta">Nenhuma foto com lugar ainda.</p>{/if}
      </div>
      <label class="marcar-opcao" title="Desligado, o app usa só o que já tem guardado">
        <input type="checkbox" checked={d.online} onchange={trocarInternet} /> Usar a internet para o mapa e os nomes dos lugares</label>
      <p class="meta pequena">Só as coordenadas vão para o OpenStreetMap, nunca as fotos. O que já foi visto fica guardado e vale sem internet.
        Cidades: GeoNames (CC BY 4.0).</p>
    {/if}
  </aside>
  <div class="caixa-mapa" bind:this={caixa}></div>
</div>
