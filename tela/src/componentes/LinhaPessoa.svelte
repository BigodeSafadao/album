<script>
  // v0.19.0: a linha do tempo de uma pessoa. Em cima, o rosto mudando com os anos; embaixo, um capítulo por ano.
  import { onDestroy } from "svelte";
  import Icone from "./Icone.svelte";
  import { api, miniatura, patch } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { criarLista } from "../lib/lista.js";
  import { numero } from "../lib/util.js";
  import { semAnimacao } from "../lib/voo.js";

  let { id, nome } = $props();
  let d = $state(null), k = $state(0), tocando = $state(false), editando = $state(false), nasc = $state(""), timer, pagina;
  async function carregar() {
    try { d = await api(`/api/pessoas/${id}/linha`); k = Math.min(k, Math.max(0, d.retratos.length - 1)); } catch (e) { avisar(e.message); }
  }
  $effect(() => { id; app.versaoDados; carregar(); });
  onDestroy(() => clearInterval(timer));

  const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  const r = $derived(d && d.retratos[k]);
  const anos = (n) => (n === 0 ? "bebê" : n === 1 ? "1 ano" : `${n} anos`);
  const rosto = (x) => `/api/rostos/${x}/imagem`;
  const juntar = (l) => (l.length < 2 ? l.join("") : l.slice(0, -1).join(", ") + " e " + l.at(-1));
  const periodo = $derived(d && d.anos.length ? (d.anos.length === 1 ? `${d.anos[0].ano}` : `${d.anos[0].ano} a ${d.anos.at(-1).ano}`) : "");

  function parar() { clearInterval(timer); tocando = false; }
  function tocar() {
    if (tocando) return parar();
    if (k >= d.retratos.length - 1) k = 0;
    tocando = true;
    timer = setInterval(() => { if (k >= d.retratos.length - 1) parar(); else k++; }, 900);
  }
  // Os próximos rostos já ficam baixados: a troca não pisca.
  $effect(() => { if (d) for (const x of d.retratos.slice(k, k + 4)) new Image().src = rosto(x.rosto); });

  function assistir(de = 0) {
    parar();
    const capitulos = d.anos.filter((a) => a.ids.length);
    if (!capitulos.length) return avisar("Ainda não há fotos para assistir.");
    app.apresentacao = { historias: capitulos.map((a) => ({ chave: `pessoa-${id}-${a.ano}`, titulo: `${a.ano}`, subtitulo: [nome, a.idade !== null && anos(a.idade)].filter(Boolean).join(" · "), ids: a.ids })),
      atual: Math.max(0, capitulos.findIndex((a) => a.ano === de)), chave: "pessoa:" + id, titulo: "", itens: [] };
  }
  const abrir = (ids, i) => { parar(); app.visor = { grade: Object.assign(criarLista(ids.map((x) => [x, null, 0, 0, 0, null, null, 0])), { sequencia: false }), chave: "lista", i }; };
  function irAoAno(ano) { pagina.querySelector(`[data-ano="${ano}"]`)?.scrollIntoView({ behavior: semAnimacao() ? "auto" : "smooth", block: "start" }); }

  async function guardarNasc(valor) {
    try { d = await patch(`/api/pessoas/${id}/nascimento`, { nascimento: valor || null }); editando = false; dadosMudaram(); }
    catch (e) { avisar(e.message); }
  }
  const dataBr = (x) => x.split("-").reverse().join("/");
</script>

<div class="linha-pessoa" bind:this={pagina}>
  {#if d && !d.anos.length}
    <div class="vazio-linha"><Icone nome="historia" tamanho={44} /><b>Ainda não há fotos com data certa</b>
      <span class="meta">A linha do tempo usa as fotos em que a IA reconheceu {nome || "esta pessoa"} e que têm uma data confiável.</span></div>
  {:else if d}
    <section class="destaque-pessoa">
      <div class="retrato">
        {#if r}
          {#key k}<img src={rosto(r.rosto)} alt="Rosto em {MESES[r.mes - 1]} de {r.ano}" />{/key}
        {:else}<span class="sem"><Icone nome="pessoa" tamanho={72} /></span>{/if}
      </div>
      <div class="ao-lado">
        {#if r}
          <p class="quando"><b>{r.ano}</b><span>{MESES[r.mes - 1]}{r.idade !== null ? ` · ${anos(r.idade)}` : ""}</span></p>
          {#if d.retratos.length > 1}
            <div class="controle">
              <button class="icone" title={tocando ? "Pausar" : "Ver o rosto mudando"} onclick={tocar}><Icone nome={tocando ? "pausa" : "play"} tamanho={28} /></button>
              <input type="range" min="0" max={d.retratos.length - 1} bind:value={k} oninput={parar} aria-label="Passar pelos retratos" />
            </div>
          {/if}
        {:else}<p class="quando"><b>{periodo}</b></p>{/if}
        <div class="acoes" style="justify-content:flex-start">
          <button class="btn" onclick={() => assistir()}><Icone nome="slides" tamanho={18} />Assistir ano por ano</button>
          {#if editando}
            <form class="nasc" onsubmit={(e) => { e.preventDefault(); guardarNasc(nasc); }}>
              <input class="campo" type="date" bind:value={nasc} aria-label="Data de nascimento" /><button class="btn sec">Salvar</button>
              <button type="button" class="btn sec" onclick={() => (editando = false)}>Cancelar</button></form>
          {:else if d.sugestao}
            <button class="btn sec" onclick={() => guardarNasc(d.sugestao)}>Nasceu em {dataBr(d.sugestao)}?</button>
          {:else}
            <button class="btn sec" title="Com ela, a idade aparece em cada ano" onclick={() => { nasc = d.nascimento || ""; editando = true; }}><Icone nome="bolo" tamanho={18} />{d.nascimento ? dataBr(d.nascimento) : "Data de nascimento"}</button>
          {/if}
        </div>
      </div>
    </section>

    {#if d.anos.length > 2}
      <nav class="anos" aria-label="Ir para o ano">{#each d.anos as a (a.ano)}<button class:ativo={r && r.ano === a.ano} onclick={() => irAoAno(a.ano)}>{a.ano}</button>{/each}</nav>
    {/if}

    <ol class="capitulos">
      {#each d.anos as a (a.ano)}
        <li data-ano={a.ano}>
          <span class="marco">{#if a.rosto}<img src={rosto(a.rosto)} alt="" loading="lazy" />{:else}<Icone nome="pessoa" tamanho={24} />{/if}</span>
          <div class="corpo">
            <h2>{a.ano}{#if a.idade !== null}<small>{anos(a.idade)}</small>{/if}
              {#if a.ids.length > 1}<button class="icone" title="Assistir {a.ano}" onclick={() => assistir(a.ano)}><Icone nome="play" tamanho={22} /></button>{/if}</h2>
            <p class="meta">{numero(a.fotos)} {a.fotos === 1 ? "foto" : "fotos"}{#if a.com.length}{" com "}{#each a.com as c, i (c.id)}<button class="link" onclick={() => ir("pessoa/" + c.id)}>{c.nome}</button>{i < a.com.length - 2 ? ", " : i === a.com.length - 2 ? " e " : ""}{/each}{/if}{a.lugares.length ? `, em ${juntar(a.lugares)}` : ""}</p>
            {#if a.ids.length}
              <div class="tira">{#each a.ids as f, i (f)}<button onclick={() => abrir(a.ids, i)} aria-label="Abrir foto"><img src={miniatura(f)} alt="" loading="lazy" /></button>{/each}</div>
            {/if}
          </div>
        </li>
      {/each}
    </ol>
    {#if d.sem_data}<p class="meta rodape">{numero(d.sem_data)} {d.sem_data === 1 ? "foto ficou" : "fotos ficaram"} de fora porque a data não é certa. <a href="#/datas">Revisar datas</a></p>{/if}
  {/if}
</div>

<style>
  .linha-pessoa { position: absolute; inset: 112px 0 0; overflow: auto; padding: 20px 32px 60px; }
  .destaque-pessoa { display: flex; align-items: center; gap: 40px; flex-wrap: wrap; max-width: 980px; margin: 0 auto 30px; }
  .retrato { position: relative; width: 220px; height: 220px; border-radius: 50%; overflow: hidden; background: var(--painel2); flex: none; box-shadow: 0 0 0 4px var(--fundo), 0 0 0 6px var(--destaque); }
  .retrato img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; animation: surgir .45s ease-out; }
  .sem { position: absolute; inset: 0; display: grid; place-items: center; color: var(--suave); }
  @keyframes surgir { from { opacity: 0; transform: scale(1.05); } }
  .ao-lado { flex: 1; min-width: 280px; }
  .quando { margin: 0; display: flex; align-items: baseline; gap: 14px; }
  .quando b { font-size: clamp(44px, 6vw, 68px); font-weight: 300; line-height: 1; font-variant-numeric: tabular-nums; }
  .quando span { color: var(--suave); font-size: 18px; }
  .controle { display: flex; align-items: center; gap: 10px; margin: 16px 0 18px -8px; max-width: 460px; }
  .controle input { flex: 1; accent-color: var(--destaque); }
  .acoes { flex-wrap: wrap; margin-top: 18px; } .controle + .acoes { margin-top: 0; }
  .nasc { display: flex; gap: 8px; flex-wrap: wrap; }
  .anos { position: sticky; top: -20px; z-index: 2; display: flex; gap: 4px; overflow-x: auto; max-width: 980px; margin: 0 auto 12px; padding: 10px 0; background: var(--fundo); }
  .anos button { border: 0; background: none; color: var(--suave); font: inherit; font-size: 14px; padding: 6px 12px; border-radius: 16px; cursor: pointer; font-variant-numeric: tabular-nums; }
  .anos button:hover { background: var(--hover); } .anos button.ativo { background: var(--destaque-fundo); color: var(--destaque); font-weight: 600; }
  .capitulos { list-style: none; margin: 0 auto; padding: 0; max-width: 980px; }
  li { position: relative; display: flex; gap: 24px; padding-bottom: 34px; scroll-margin-top: 50px; }
  li::before { content: ""; position: absolute; left: 31px; top: 64px; bottom: 0; width: 2px; background: var(--borda); }
  li:last-child::before { display: none; }
  .marco { width: 64px; height: 64px; border-radius: 50%; overflow: hidden; background: var(--painel2); display: grid; place-items: center; color: var(--suave); flex: none; }
  .marco img { width: 100%; height: 100%; object-fit: cover; }
  .corpo { flex: 1; min-width: 0; }
  h2 { margin: 4px 0 2px; font-size: 24px; font-weight: 500; display: flex; align-items: center; gap: 10px; min-height: 40px; font-variant-numeric: tabular-nums; }
  h2 small { font-size: 15px; font-weight: 400; color: var(--suave); }
  .corpo .meta { margin: 0 0 12px; line-height: 1.5; }
  .link { border: 0; background: none; padding: 0; color: var(--destaque); font: inherit; cursor: pointer; } .link:hover { text-decoration: underline; }
  .tira { display: grid; grid-template-columns: repeat(auto-fill, minmax(128px, 1fr)); gap: 6px; }
  .tira button { border: 0; padding: 0; background: var(--painel2); border-radius: 10px; overflow: hidden; aspect-ratio: 1; cursor: pointer; }
  .tira img { width: 100%; height: 100%; object-fit: cover; display: block; transition: transform .35s cubic-bezier(.22,.8,.24,1); } .tira button:hover img { transform: scale(1.05); }
  .rodape { max-width: 980px; margin: 0 auto; }
  .vazio-linha { display: flex; flex-direction: column; align-items: center; gap: 10px; text-align: center; padding: 80px 20px; color: var(--suave); } .vazio-linha b { color: var(--texto); font-weight: 500; font-size: 18px; } .vazio-linha .meta { max-width: 46ch; }
</style>
