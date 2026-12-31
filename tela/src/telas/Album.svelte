<script>
  import { untrack } from "svelte";
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, apagar, patch, miniatura } from "../lib/api.js";
  import { app, apresentar, avisar, criarVideo, escolherMusica, ir } from "../lib/estado.svelte.js";
  import { criarLista } from "../lib/lista.js";
  import { duracao, numero, periodo, Prefs } from "../lib/util.js";

  let { id } = $props();
  let album = $state(null);
  let nome = $state("");
  let episodios = $state(null);      // só nos álbuns automáticos de séries
  let marcaVisto = $state(0);        // muda quando volta do visualizador (atualiza "assistido")

  async function carregar() {
    try {
      album = await api(`/api/albuns/${id}`); nome = album.nome;
      episodios = album.serie ? await api(`/api/albuns/${id}/itens`) : null;
    } catch (e) { avisar(e.message); ir("albuns"); }
  }
  $effect(() => { app.versaoDados; id; carregar(); });
  $effect(() => { if (!app.visor) untrack(() => marcaVisto++); });

  async function renomear() {
    if (!album || nome.trim() === album.nome) return;
    album = await patch(`/api/albuns/${id}`, { nome });
    nome = album.nome;
  }
  function apagarAlbum() {
    app.dialogo = {
      tipo: "confirmar", titulo: `Apagar o álbum "${album.nome}"?`, botao: "Apagar álbum", perigo: true,
      texto: album.serie ? "Os vídeos continuam no app e no seu HD. Este álbum automático não volta a ser criado."
                         : "Só o álbum é apagado. As fotos continuam no app e no seu HD.",
      aoConfirmar: async () => { await apagar(`/api/albuns/${id}`); avisar("Álbum apagado"); ir("albuns"); },
    };
  }

  // ------------------------------------------------------------------ séries
  const progresso = (it) => { marcaVisto; const p = Prefs.ler("pos." + it[0], null); return p && it[5] ? Math.min(1, (p * 1000) / it[5]) : 0; };
  const visto = (it) => { marcaVisto; return !!Prefs.ler("visto." + it[0], false); };
  function abrir(i) { app.visor = { grade: criarLista(episodios), chave: "lista", i }; }
  let continuar = $derived.by(() => {
    if (!episodios || !episodios.length) return null;
    marcaVisto;
    let i = episodios.findIndex((it) => Prefs.ler("pos." + it[0], null));
    if (i < 0) { const u = episodios.map(visto).lastIndexOf(true); i = u >= 0 && u < episodios.length - 1 ? u + 1 : 0; }
    return { i, texto: (i === 0 && !visto(episodios[0]) && !progresso(episodios[0]) ? "Assistir" : "Continuar") + " · " + episodios[i][8].split(" · ")[0] };
  });
</script>

<div class="cab-pagina">
  <button class="icone" title="Voltar para Álbuns" onclick={() => ir("albuns")}><Icone nome="voltar" /></button>
  <input class="titulo-editavel" bind:value={nome} onblur={renomear} title="Clique para mudar o nome"
         onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
  {#if album}<span class="sub">{numero(album.quantidade)} {album.serie ? (album.quantidade === 1 ? "vídeo" : "vídeos") : (album.quantidade === 1 ? "item" : "itens")}{album.serie && album.duracao_ms ? " · " + duracao(album.duracao_ms) : (album.inicio ? " · " + periodo(album.inicio, album.fim) : "")}</span>{/if}
  <span class="espaco"></span>
  {#if album && album.serie}
    {#if continuar}<button class="btn" onclick={() => abrir(continuar.i)}><Icone nome="play" tamanho={20} />{continuar.texto}</button>{/if}
  {:else}
    {#if album && album.quantidade}<button class="btn" onclick={() => apresentar({ fonte: "album:" + id, titulo: album.nome })}><Icone nome="slides" tamanho={20} />Assistir</button>
      <button class="btn sec" onclick={() => criarVideo({ fonte: "album:" + id, titulo: album.nome })} title="Vídeo MP4 com música"><Icone nome="filme" tamanho={20} />Criar vídeo</button>
      <button class="icone" onclick={() => escolherMusica({ chave: "album:" + id, titulo: album.nome })} title="Música deste álbum"><Icone nome="musica" /></button>{/if}
    <button class="btn sec" title="Adicionar fotos ao álbum" onclick={() => (app.escolhendo = { albumId: +id, nome: album ? album.nome : "" })}><Icone nome="adicionar" tamanho={20} />Adicionar fotos</button>
  {/if}
  <button class="btn perigo" onclick={apagarAlbum}><Icone nome="lixeira" tamanho={20} />Apagar álbum</button>
</div>
{#if album && album.serie}
  <div class="tela-pagina" style="position:absolute;inset:64px 0 0 0;padding-top:6px">
    <p class="sub linha-icone" style="margin-bottom:18px"><Icone nome="serie" tamanho={16} /> Álbum automático: o app juntou os vídeos com o mesmo nome e número, em ordem.
      No fim de cada episódio, o próximo começa sozinho.</p>
    <div class="grade-episodios">
      {#each episodios || [] as it, i (it[0])}
        <button class="episodio" onclick={() => abrir(i)}>
          <div class="capa" style="background-color:{it[6] || 'var(--placeholder)'};background-image:url({miniatura(it[0], 'p')})">
            <span class="play"><Icone nome="play" tamanho={34} /></span>
            {#if it[5]}<span class="dur">{duracao(it[5])}</span>{/if}
            {#if visto(it)}<span class="visto"><Icone nome="check" tamanho={14} />Assistido</span>{/if}
            {#if progresso(it)}<span class="barra-visto"><span style="width:{progresso(it) * 100}%"></span></span>{/if}
          </div>
          <div class="nome">{it[8].split(" · ")[0]}</div>
          <div class="meta" title={it[9]}>{it[8].split(" · ").slice(1).join(" · ") || it[9]}</div>
        </button>
      {/each}
    </div>
  </div>
{:else if album}
  {#key id}
    <Grade fonte={"album:" + id} topo={64} ativa={!app.escolhendo} vazioTitulo="Álbum vazio"
           vazioTexto="Use “+ Adicionar fotos”, ou selecione fotos na tela Fotos e escolha ＋ “Adicionar a um álbum”." />
  {/key}
{/if}
