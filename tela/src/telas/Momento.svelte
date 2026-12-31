<script>
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, patch, post } from "../lib/api.js";
  import { app, apresentar, avisar, criarVideo, escolherMusica, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let { id } = $props();
  let m = $state(null);
  let nome = $state("");
  async function carregar() {
    try { m = await api(`/api/momentos/${id}`); nome = m.titulo; } catch (e) { avisar(e.message); ir("momentos"); }
  }
  $effect(() => { id; app.versaoDados; carregar(); });
  async function renomear() {
    if (!m || !nome.trim() || nome.trim() === m.titulo) { nome = m ? m.titulo : nome; return; }
    m = await patch(`/api/momentos/${id}`, { titulo: nome });
  }
  async function esconder() {
    await patch(`/api/momentos/${id}`, { oculto: !m.oculto });
    avisar(m.oculto ? "O momento voltou" : "Momento escondido", m.oculto ? {} : { rotulo: "Desfazer", acao: () => patch(`/api/momentos/${id}`, { oculto: false }).then(carregar) });
    if (!m.oculto) ir("momentos"); else carregar();
  }
  async function virarAlbum() {
    const r = await post(`/api/momentos/${id}/album`);
    avisar(`Álbum criado com ${numero(r.fotos)} fotos`, { rotulo: "Abrir", acao: () => ir("album/" + r.album_id) });
  }
  const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
  const quando = (x) => `${+x.slice(8, 10)} de ${MESES[+x.slice(5, 7) - 1]} de ${x.slice(0, 4)}`;
</script>

<div class="cab-pagina">
  <button class="icone" title="Voltar para Momentos" onclick={() => ir("momentos")}><Icone nome="voltar" /></button>
  <input class="titulo-editavel" bind:value={nome} onblur={renomear} title="Clique para mudar o nome"
         onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
  {#if m}<span class="sub">{quando(m.inicio)}{m.inicio.slice(0, 10) !== m.fim.slice(0, 10) ? " a " + quando(m.fim) : ""} · {numero(m.quantidade)} fotos</span>{/if}
  <span class="espaco"></span>
  {#if m}
    <button class="btn" onclick={() => apresentar({ fonte: "momento:" + id, titulo: m.titulo, subtitulo: quando(m.inicio) })}><Icone nome="slides" tamanho={20} />Assistir</button>
    <button class="btn sec" onclick={() => criarVideo({ fonte: "momento:" + id, titulo: m.titulo, subtitulo: quando(m.inicio) })} title="Vídeo MP4 com música, para mandar no WhatsApp"><Icone nome="filme" tamanho={20} />Criar vídeo</button>
    <button class="icone" onclick={() => escolherMusica({ chave: "momento:" + id, titulo: m.titulo })} title="Música deste momento"><Icone nome="musica" /></button>
    <button class="icone" onclick={virarAlbum} title="Salvar como álbum (guarda como um álbum seu)"><Icone nome="albumMais" /></button>
    <button class="icone" onclick={esconder} title={m.oculto ? "Mostrar de novo na lista de momentos" : "Esconder da lista de momentos"}><Icone nome={m.oculto ? "olho" : "olhoFechado"} /></button>
  {/if}
</div>
{#key id}
  <Grade fonte={"momento:" + id} topo={64} ativa={!app.escolhendo} vazioTitulo="Nenhuma foto neste momento"
         vazioTexto="As fotos deste momento mudaram de data ou saíram do app." />
{/key}
