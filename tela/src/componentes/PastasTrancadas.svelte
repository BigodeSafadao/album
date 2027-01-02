<script>
  // A entrada da Pasta trancada: tudo já separado em pastas, para ir direto ao que você quer ver.
  import Icone from "./Icone.svelte";
  import { api, miniatura } from "../lib/api.js";
  import { app, avisar } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let { tipo = null, aoAbrir } = $props();
  let r = $state(null), minhas = $state(null), todas = $state(false), pedido = 0;
  async function carregar(t) {
    const meu = ++pedido, q = t ? "?tipo=" + t : "";
    api("/api/trancada/minhas" + q).then((x) => { if (meu === pedido) minhas = x; }).catch(() => {});
    try { const x = await api("/api/trancada/pastas" + q); if (meu === pedido) r = x; }
    catch (e) { if (meu === pedido) avisar(e.message); }
  }
  $effect(() => { app.versaoDados; carregar(tipo); });
  const cab = $derived(tipo ? "trancada." + tipo : "trancada");
  const com = $derived(r ? r.pessoas.filter((p) => p.nome) : []), sem = $derived(r ? r.pessoas.filter((p) => !p.nome) : []);
  const itens = (n) => `${numero(n)} ${n === 1 ? "item" : "itens"}`;
  let verSem = $state(false);
  const nova = () => { app.dialogo = { tipo: "pasta-trancada", aoCriar: (p) => aoAbrir(p.fonte) }; };
  const noHd = $derived(r ? (todas ? r.no_hd : r.no_hd.slice(0, 8)) : []);
</script>

{#snippet cartao(nome, n, capa, fonte, icone, onde)}
  <button class="album-cartao cartao-pt" title={onde || nome} onclick={() => aoAbrir(fonte)}>
    <div class="capa" style={capa ? `background-image:url(${miniatura(capa)})` : ""}>{#if !capa}<Icone nome={icone} tamanho={38} />{/if}</div>
    <div class="nome">{nome}</div>
    <div class="meta">{itens(n)}</div>
    {#if onde}<div class="meta onde">{onde}</div>{/if}
  </button>
{/snippet}
{#snippet pessoa(p)}
  <button class="cartao-pessoa" onclick={() => aoAbrir(p.fonte)}>
    <span class="circulo-grande"><img src="/api/rostos/{p.rosto}/imagem" alt="" loading="lazy" /></span>
    <b>{p.nome || "Sem nome"}</b><small>{itens(p.n)}</small>
  </button>
{/snippet}

<div class="rolagem-pt" tabindex="-1">
  {#if r}
    {#if r.conferir}
      <div class="conferir-pt"><Icone nome="ia" tamanho={26} /><div><b>A IA pode ter errado em algumas</b>
        <span>{itens(r.conferir)} que ela guardou sozinha e você ainda não conferiu. Começa pelo que ela tem menos certeza.</span></div>
        <button class="btn" onclick={() => aoAbrir(cab + ":conferir")}>Conferir</button></div>
    {/if}
    <section>
      <div class="grade-albuns">
        {@render cartao("Tudo", r.total.n, r.total.capa, cab, "cadeadoAberto")}
        {#each r.estilos as e (e.id)}{@render cartao(e.nome, e.n, e.capa, e.fonte, "fotos")}{/each}
      </div>
    </section>

    <section>
      <div class="cab-pt"><h2>Suas pastas</h2><button class="btn sec" onclick={nova}><Icone nome="adicionar" tamanho={18} />Nova pasta</button></div>
      {#if minhas === null}<span class="giro pequeno"></span>
      {:else if minhas.length}
        <div class="grade-albuns">{#each minhas as p (p.id)}{@render cartao(p.nome, p.n, p.capa, p.fonte, "pasta")}{/each}</div>
      {:else}<p class="meta">Crie uma pasta para o gênero que quiser. Escreva o que procura e a IA enche a pasta sozinha.</p>{/if}
    </section>

    {#if r.pessoas.length}
      <section>
        <div class="cab-pt"><h2>Pessoas</h2></div>
        {#if com.length}<div class="grade-pessoas">{#each com as p (p.id)}{@render pessoa(p)}{/each}</div>{/if}
        {#if sem.length}
          <button class="link-sutil" onclick={() => (verSem = !verSem)}>{verSem ? "Esconder as sem nome" : `Mostrar ${numero(sem.length)} sem nome`}</button>
          {#if verSem || !com.length}<div class="grade-pessoas">{#each sem as p (p.id)}{@render pessoa(p)}{/each}</div>{/if}
        {/if}
      </section>
    {/if}

    {#if r.no_hd.length}
      <section>
        <div class="cab-pt"><h2>Onde estão no HD</h2></div>
        <div class="grade-albuns">{#each noHd as p (p.fonte)}{@render cartao(p.nome, p.n, p.capa, p.fonte, "pasta", p.onde)}{/each}</div>
        {#if r.no_hd.length > 8}<button class="link-sutil" onclick={() => (todas = !todas)}>{todas ? "Mostrar menos" : `Mostrar as ${numero(r.no_hd.length)} pastas`}{todas && r.no_hd_total > r.no_hd.length ? ` (de ${numero(r.no_hd_total)})` : ""}</button>{/if}
      </section>
    {/if}
  {:else}<div class="espera-pt"><span class="giro"></span></div>{/if}
</div>

<style>
  .rolagem-pt { position: absolute; inset: 64px 0 0; overflow: auto; padding: 12px 28px 60px 20px; outline: none; }
  section { margin: 0 0 34px; max-width: 1700px; }
  .conferir-pt { display: flex; align-items: center; gap: 16px; background: var(--painel); border: 1px solid var(--borda); border-radius: 18px; padding: 16px 20px; margin: 4px 0 26px; max-width: 900px; }
  .conferir-pt div { flex: 1; display: grid; gap: 3px; } .conferir-pt span { color: var(--suave); font-size: 14px; line-height: 1.4; }
  .cab-pt { display: flex; align-items: center; gap: 16px; margin: 0 0 14px; }
  .cab-pt h2 { margin: 0; font-size: 18px; font-weight: 500; }
  .cab-pt .btn { display: inline-flex; gap: 6px; align-items: center; }
  .grade-albuns { grid-template-columns: repeat(auto-fill, minmax(168px, 1fr)); }
  .cartao-pt { border: 0; background: none; padding: 0; font: inherit; text-align: left; min-width: 0; }
  .onde { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .espera-pt { display: grid; place-items: center; height: 60%; }
  .link-sutil { margin-top: 12px; }
</style>
