<script>
  // Pessoas (Etapa 7.2): os rostos que a IA juntou. Dê nome, junte quem está repetido, esconda quem não interessa.
  import Icone from "../componentes/Icone.svelte";
  import { api, patch } from "../lib/api.js";
  import { comPrevia } from "../lib/cache.js";
  import { removerPessoa } from "../lib/pessoas.js";
  import { app, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let dados = $state(null), ocultas = $state(false), erro = $state(null), ia = $state(null);
  $effect(() => {
    app.versaoDados; Math.floor(app.novidades / 5);
    carregar();
    api("/api/ia").then((r) => (ia = r)).catch(() => {});
  });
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

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:12px">
    <h1 style="margin:0">Pessoas</h1>
    <span class="espaco" style="flex:1"></span>
    {#if dados && (dados.ocultas || ocultas)}
      <label class="meta" style="display:flex;gap:6px;align-items:center;cursor:pointer">
        <input type="checkbox" bind:checked={ocultas} /> Mostrar as removidas{dados.ocultas ? ` (${dados.ocultas})` : ""}</label>
    {/if}
  </div>
  <p class="sub">A IA junta os rostos parecidos. Clique numa pessoa para dar o nome, juntar com outra ou corrigir.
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
          {/each}
        </div>
      {/if}
    {/each}
  {/if}
</div>
