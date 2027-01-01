<script>
  // Pastas: as pastas das bibliotecas, como no Explorador, só que com as fotos (Etapa 4.2).
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura, patch } from "../lib/api.js";
  import { app, avisar, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let { bib = null, caminho = "", tudo = false } = $props();
  let dados = $state(null);

  const link = (b, c, verTudo) => `#/${verTudo ? "pasta" : "pastas"}/${b}/${encodeURIComponent(c || "")}`;

  async function carregar() {
    try {
      dados = await api(bib ? `/api/pastas?biblioteca=${bib}&caminho=${encodeURIComponent(caminho || "")}` : "/api/pastas");
    } catch (e) { avisar(e.message); ir("pastas"); }
  }
  $effect(() => { bib; caminho; app.versaoDados; carregar(); });

  let mostrarGrade = $derived(!!(bib && dados && dados.biblioteca && (tudo || !dados.pastas.length)));
  let subpasta = $derived(!!(dados && dados.biblioteca && dados.caminho !== dados.biblioteca.base));

  function naoMostrar() {
    const b = dados.biblioteca;
    const rel = dados.caminho.slice(b.base ? b.base.length + 1 : 0);
    app.dialogo = {
      tipo: "confirmar", titulo: `Não mostrar a pasta "${rel.split("/").pop()}" no app?`, botao: "Não mostrar",
      texto: `As fotos e vídeos de “${rel}” saem do app (o que você organizou fica guardado).\n\nNADA é apagado do HD. Para desfazer: Meus HDs → ${b.nome} → Opções.`,
      aoConfirmar: async () => {
        const bibs = await api("/api/bibliotecas");
        const atual = bibs.find((x) => x.id === b.id);
        await patch(`/api/bibliotecas/${b.id}`, { pastas_excluidas: [...(atual.pastas_excluidas || []), rel] });
        avisar("Pasta escondida do app");
        const pai = dados.trilha[dados.trilha.length - 2];
        location.hash = link(b.id, pai ? pai.caminho : b.base);
      },
    };
  }
</script>

{#if dados}
  <div class="cab-pagina">
    <button class="icone" title="Voltar" onclick={() => (bib ? history.back() : ir("albuns"))}><Icone nome="voltar" /></button>
    <div class="trilha">
      <a href="#/pastas">Pastas</a>
      {#each dados.trilha as t, i}
        <span>›</span>
        {#if i === dados.trilha.length - 1 && !(tudo && dados.pastas.length)}<b>{t.nome}</b>
        {:else}<a href={link(dados.biblioteca.id, t.caminho)}>{t.nome}</a>{/if}
      {/each}
    </div>
    {#if dados.biblioteca}<span class="sub">{numero(dados.total)} {dados.total === 1 ? "item" : "itens"}</span>{/if}
    <span class="espaco"></span>
    {#if subpasta}<button class="btn sec" onclick={naoMostrar} title="Tira a pasta do app (nada é apagado do HD)">Não mostrar no app</button>{/if}
  </div>

  {#if mostrarGrade}
    {#key bib + "|" + dados.caminho}
      <Grade fonte={`pasta:${bib}:${dados.caminho}`} topo={64} ativa={!app.escolhendo} vazioTitulo="Pasta vazia"
             vazioTexto="Nenhuma foto ou vídeo lido nesta pasta." />
    {/key}
  {:else}
    <div class="tela-pagina" style="position:absolute;inset:64px 0 0 0;padding-top:8px">
      {#if !bib && !dados.pastas.length}
        <div class="vazio-linha"><h2>Nenhuma pasta ainda</h2><p>Adicione as pastas com suas fotos em <a href="#/bibliotecas">Meus HDs</a>.</p></div>
      {/if}
      <div class="grade-albuns pastas">
        {#if bib && dados.total}
          <a class="album-cartao" href={link(bib, dados.caminho, true)}>
            <div class="capa tudo"><Icone nome="fotos" tamanho={44} /><span>Ver tudo</span></div>
            <div class="nome">Todas desta pasta</div>
            <div class="meta">{numero(dados.total)} itens{dados.aqui ? ` · ${numero(dados.aqui)} soltos aqui` : ""}</div>
          </a>
        {/if}
        {#each dados.pastas as p (p.biblioteca_id + p.caminho)}
          <a class="album-cartao" href={link(p.biblioteca_id, p.caminho)}>
            <div class="capa" style={p.capa_id ? `background-image:url(${miniatura(p.capa_id)})` : ""}>{#if !p.capa_id}<Icone nome="pastaFechada" tamanho={48} />{/if}
              <span class="selo-pasta"><Icone nome="pasta" tamanho={16} /></span></div>
            <div class="nome" title={p.nome}>{p.nome}</div>
            <div class="meta">{numero(p.quantidade)} {p.quantidade === 1 ? "item" : "itens"}</div>
          </a>
        {/each}
      </div>
    </div>
  {/if}
{/if}
