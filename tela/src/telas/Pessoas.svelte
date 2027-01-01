<script>
  // Pessoas (Etapa 7.2): os rostos que a IA juntou. Dê nome, junte quem está repetido, esconda quem não interessa.
  import Icone from "../componentes/Icone.svelte";
  import RevisarPares from "../componentes/RevisarPares.svelte";
  import { api, patch, post } from "../lib/api.js";
  import { comPrevia } from "../lib/cache.js";
  import { removerPessoa } from "../lib/pessoas.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let dados = $state(null), ocultas = $state(false), erro = $state(null), ia = $state(null);
  $effect(() => {
    app.versaoDados; Math.floor(app.novidades / 5);
    carregar();
    api("/api/ia").then((r) => (ia = r)).catch(() => {});
    api("/api/pessoas/parecidas?n=0").then((r) => (pares = r.total + r.talvez)).catch(() => {});
  });
  // Juntar várias de uma vez: "estas 3 são a mesma".
  let pares = $state(0), conferindo = $state(false), juntando = $state(false), escolhidas = $state([]), ocupado = $state(false);
  const marcar = (id) => (escolhidas = escolhidas.includes(id) ? escolhidas.filter((x) => x !== id) : [...escolhidas, id]);
  function sairDeJuntar() { juntando = false; escolhidas = []; }
  function juntar() {
    const ps = dados.pessoas.filter((p) => escolhidas.includes(p.id)).sort((a, b) => !a.nome - !b.nome || b.fotos - a.fotos);
    if (ps.length < 2) return;
    const nomes = ps.filter((p) => p.nome).map((p) => p.nome), fica = ps[0];
    app.dialogo = { tipo: "confirmar", titulo: `Juntar as ${ps.length}?`, botao: "Juntar",
      texto: `As fotos de todas passam para ${fica.nome || "uma só pessoa"}, e a IA aprende esses rostos.`
        + (nomes.length > 1 ? `\n\nAtenção: você escolheu pessoas com nomes diferentes (${nomes.join(", ")}). Só o nome ${fica.nome} continua.` : ""),
      aoConfirmar: async () => {
        ocupado = true;
        try {
          for (const p of ps.slice(1)) await post(`/api/pessoas/${fica.id}/juntar`, { outra: p.id });
          avisar(fica.nome ? `Tudo junto em ${fica.nome}` : "Juntadas. Clique na pessoa para dar o nome.");
          sairDeJuntar();
        } catch (e) { avisar(e.message); }
        ocupado = false; dadosMudaram();
      } };
  }
  function tecla(e) { if (juntando && e.key === "Escape" && !app.dialogo) { e.stopPropagation(); sairDeJuntar(); } }
  function carregar() {
    comPrevia(`/api/pessoas?ocultas=${ocultas}`, (r) => { dados = r; erro = null; }, api).catch((e) => (erro = e.message));
  }
  async function voltar(p) {
    try { await patch(`/api/pessoas/${p.id}`, { oculta: false }); carregar(); } catch (e) { erro = e.message; }
  }
  const lendo = $derived(dados && dados.leitura.feitas < dados.leitura.total);
  const comNome = $derived(dados ? dados.pessoas.filter((p) => p.nome) : []);
  const semNome = $derived(dados ? dados.pessoas.filter((p) => !p.nome) : []);
</script>

<svelte:window onkeydowncapture={tecla} />

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:12px">
    <h1 style="margin:0">Pessoas</h1>
    <span class="espaco" style="flex:1"></span>
    {#if dados && (dados.ocultas || ocultas)}
      <label class="meta" style="display:flex;gap:6px;align-items:center;cursor:pointer">
        <input type="checkbox" bind:checked={ocultas} /> Mostrar as removidas{dados.ocultas ? ` (${dados.ocultas})` : ""}</label>
    {/if}
    {#if pares && !juntando}<button class="btn" title="A IA acha que estas podem ser a mesma pessoa" onclick={() => (conferindo = true)}><Icone nome="ajuda" tamanho={20} />São a mesma? {numero(pares)}</button>{/if}
    {#if dados && dados.pessoas.length > 1 && !juntando}<button class="btn sec" title="Escolher várias que são a mesma pessoa" onclick={() => (juntando = true)}><Icone nome="pessoa" tamanho={20} />Juntar</button>{/if}
  </div>
  <p class="sub">A IA junta os rostos parecidos. Clique numa pessoa para dar o nome ou corrigir.
    A mesma pessoa apareceu duas vezes? Use <b>Juntar</b>.
    O <b>×</b> tira da lista quem você não conhece (e rostos parecidos não voltam). Tudo fica só no app: as fotos não mudam.</p>

  {#if ia && (!ia.ligada || !ia.rostos_ligado || !ia.modelo_rostos.pronto) && !(dados && dados.pessoas.length)}
    <div class="cartao aviso-ia">
      <Icone nome="pessoa" tamanho={36} />
      <div>
        <h3>Reconhecer pessoas</h3>
        <p class="meta">{!ia.ligada ? "Ligue a inteligência artificial" : !ia.rostos_ligado ? "Ligue “Reconhecer pessoas”" : "Baixe o modelo de rostos (~180 MB)"}
          em Ferramentas → Inteligência artificial. Roda no seu PC: nenhuma foto sai do computador.</p>
        <div class="acoes" style="justify-content:flex-start"><button class="btn" onclick={() => ir("ia")}>Abrir Inteligência artificial</button></div>
      </div>
    </div>
  {:else if erro}
    <p class="erro">{erro}</p>
  {:else if dados}
    {#if ia && (!ia.ligada || !ia.rostos_ligado)}
      <p class="meta">“Reconhecer pessoas” está desligado: as pessoas já achadas continuam aqui, mas fotos novas não entram.
        <a href="#/ia">Ligar</a></p>
    {:else if lendo}
      <p class="meta">Procurando rostos: {numero(dados.leitura.feitas)} de {numero(dados.leitura.total)} fotos.
        As pessoas vão aparecendo enquanto isso.</p>
    {/if}
    {#if !dados.pessoas.length}
      <p class="meta" style="margin-top:20px">{lendo ? "Ainda juntando os rostos…" : "Nenhuma pessoa encontrada ainda. Uma pessoa aparece quando o mesmo rosto está em pelo menos 3 fotos."}</p>
    {/if}
    {#each [["", comNome], ["Sem nome", semNome]] as [titulo, lista]}
      {#if lista.length}
        {#if titulo}<h2>{titulo} <span class="meta">({lista.length})</span></h2>{/if}
        <div class="grade-pessoas">
          {#each lista as p (p.id)}
            {#if juntando}
            <button class="cartao-pessoa" class:escolhida={escolhidas.includes(p.id)} aria-pressed={escolhidas.includes(p.id)} onclick={() => marcar(p.id)}>
              <span class="circulo-grande">{#if p.capa}<img src="/api/rostos/{p.capa}/imagem" alt="" loading="lazy" />{/if}</span>
              {#if escolhidas.includes(p.id)}<span class="selo-escolhida"><Icone nome="check" tamanho={18} /></span>{/if}
              <b>{p.nome || "Sem nome"}</b><small>{numero(p.fotos)} {p.fotos === 1 ? "foto" : "fotos"}</small>
            </button>
            {:else}
            <div class="cartao-pessoa" class:oculta={p.oculta}>
              <a class="circulo-grande" href="#/pessoa/{p.id}">{#if p.capa}<img src="/api/rostos/{p.capa}/imagem" alt="" loading="lazy" />{/if}</a>
              {#if p.oculta}
                <button class="tirar-pessoa voltar" title="Voltar para a lista" onclick={() => voltar(p)}><Icone nome="olho" tamanho={14} /></button>
              {:else}
                <button class="tirar-pessoa" title="Remover da lista (não conheço). Fotos parecidas também não voltam."
                        aria-label="Remover {p.nome || 'pessoa'}" onclick={() => removerPessoa(p, carregar)}><Icone nome="fechar" tamanho={14} /></button>
              {/if}
              <a class="nome-pessoa" href="#/pessoa/{p.id}"><b>{p.nome || "Adicionar nome"}</b>
                <small>{numero(p.fotos)} {p.fotos === 1 ? "foto" : "fotos"}{p.oculta ? " · removida" : ""}</small></a>
            </div>
            {/if}
          {/each}
        </div>
      {/if}
    {/each}
  {/if}
</div>
{#if juntando}
  <div class="barra-juntar">
    <span>{escolhidas.length < 2 ? "Clique em todas que são a mesma pessoa" : `${escolhidas.length} escolhidas`}</span>
    <button class="btn sec" onclick={sairDeJuntar}>Cancelar</button>
    <button class="btn" disabled={escolhidas.length < 2 || ocupado} onclick={juntar}>{ocupado ? "Juntando…" : "Juntar"}</button>
  </div>
{/if}
{#if conferindo}<RevisarPares aoFechar={() => (conferindo = false)} />{/if}
