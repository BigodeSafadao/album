<script>
  import { onMount } from "svelte";
  import Aviso from "./componentes/Aviso.svelte";
  import Ajuda from "./componentes/Ajuda.svelte";
  import BarraSelecao from "./componentes/BarraSelecao.svelte";
  import Confirmar from "./componentes/Confirmar.svelte";
  import DialogoAlbum from "./componentes/DialogoAlbum.svelte";
  import DialogoData from "./componentes/DialogoData.svelte";
  import DialogoPessoa from "./componentes/DialogoPessoa.svelte";
  import DialogoItem from "./componentes/DialogoItem.svelte";
  import Item from "./telas/Item.svelte";
  import DialogoPastaTrancada from "./componentes/DialogoPastaTrancada.svelte";
  import DialogoMarcador from "./componentes/DialogoMarcador.svelte";
  import Grade from "./componentes/Grade.svelte";
  import Nav from "./componentes/Nav.svelte";
  import Topo from "./componentes/Topo.svelte";
  import Visor from "./componentes/Visor.svelte";
  import Album from "./telas/Album.svelte";
  import Albuns from "./telas/Albuns.svelte";
  import Arquivo from "./telas/Arquivo.svelte";
  import Bibliotecas from "./telas/Bibliotecas.svelte";
  import Datas from "./telas/Datas.svelte";
  import Marcador from "./telas/Marcador.svelte";
  import Marcadores from "./telas/Marcadores.svelte";
  import Pastas from "./telas/Pastas.svelte";
  import Backup from "./telas/Backup.svelte";
  import Copias from "./telas/Copias.svelte";
  import Ferramentas from "./telas/Ferramentas.svelte";
  import Limpeza from "./telas/Limpeza.svelte";
  import SemBackup from "./telas/SemBackup.svelte";
  import Trancada from "./telas/Trancada.svelte";
  import Momentos from "./telas/Momentos.svelte";
  import Momento from "./telas/Momento.svelte";
  import Periodo from "./telas/Periodo.svelte";
  import Retrospectiva from "./telas/Retrospectiva.svelte";
  import Atualizacao from "./componentes/Atualizacao.svelte";
  import EscolherMusica from "./componentes/EscolherMusica.svelte";
  import NomesMusicas from "./componentes/NomesMusicas.svelte";
  import Desempenho from "./telas/Desempenho.svelte";
  import Recepcao from "./telas/Recepcao.svelte";
  import Mapa from "./telas/Mapa.svelte";
  import Lugar from "./telas/Lugar.svelte";
  import DialogoLugar from "./componentes/DialogoLugar.svelte";
  import Editor from "./componentes/Editor.svelte";
  import Colagem from "./componentes/Colagem.svelte";
  import Celular from "./telas/Celular.svelte";
  import Busca from "./telas/Busca.svelte";
  import Iguais from "./telas/Iguais.svelte";
  import Colecao from "./telas/Colecao.svelte";
  import IA from "./telas/IA.svelte";
  import Explorar from "./telas/Explorar.svelte";
  import Pessoas from "./telas/Pessoas.svelte";
  import Pessoa from "./telas/Pessoa.svelte";
  import Textos from "./telas/Textos.svelte";
  import ExportarVideo from "./componentes/ExportarVideo.svelte";
  import Apresentacao from "./componentes/Apresentacao.svelte";
  import Inicio from "./telas/Inicio.svelte";
  import Privacidade from "./telas/Privacidade.svelte";
  import EscolherFotos from "./telas/EscolherFotos.svelte";
  import Favoritos from "./telas/Favoritos.svelte";
  import Arrumar from "./telas/Arrumar.svelte";
  import Lixeira from "./telas/Lixeira.svelte";
  import { api } from "./lib/api.js";
  import { app, atualizarMotor } from "./lib/estado.svelte.js";
  import { comSelecao } from "./lib/selecao.js";
  import { digitando } from "./lib/util.js";

  const TELAS = ["inicio", "privacidade", "fotos", "favoritos", "albuns", "album", "arquivo", "lixeira", "bibliotecas",
                 "datas", "marcadores", "marcador", "pastas", "pasta", "trancada", "ferramentas", "copias", "backup",
                 "limpeza", "sembackup", "momentos", "momento", "periodo", "retrospectiva", "celular",
                 "busca", "parecidas", "ia", "explorar", "pessoas", "pessoa", "textos", "item", "iguais", "colecao", "mapa", "lugar", "recepcao", "desempenho", "arrumar"];
  const COM_ID = { album: "albuns", marcador: "marcadores", pasta: "pastas", sembackup: "backup", momento: "momentos",
                   periodo: "momentos", retrospectiva: "momentos", pessoa: "pessoas", item: "explorar" };

  // Entrar num lugar de dentro desliza para um lado; voltar, para o outro; trocar de item do menu, sobe de leve.
  const DENTRO = new Set([...Object.keys(COM_ID), "busca", "parecidas", "textos", "colecao", "lugar", "copias", "iguais", "backup", "limpeza", "ia", "recepcao", "desempenho",
                          "datas", "arrumar", "celular", "bibliotecas", "privacidade", "favoritos", "pastas", "marcadores"]);
  const nivel = (t) => (t === "pasta" || t === "marcador" || t === "sembackup" ? 2 : DENTRO.has(t) ? 1 : 0);
  let sentido = $state("lado");

  function rotear() {
    const partes = location.hash.replace(/^#\/?/, "").split("/");
    if (partes[0] === "unidades") partes[0] = "bibliotecas";       // endereço antigo: as duas telas viraram "Meus HDs"
    let tela = TELAS.includes(partes[0]) ? partes[0] : "inicio";
    const id = /^\d+$/.test(partes[1] || "") ? partes[1] : null;
    let caminho = "";
    try { caminho = decodeURIComponent(partes.slice(tela === "busca" || tela === "colecao" || tela === "lugar" ? 1 : 2).join("/")); } catch (e) {}
    if (COM_ID[tela] && !id) tela = COM_ID[tela];
    if ((tela === "busca" || tela === "colecao") && !caminho.trim()) tela = "explorar";
    if (tela === "lugar" && !caminho.trim()) tela = "mapa";
    const d = nivel(tela) - nivel(app.rota.tela);
    sentido = d > 0 ? "frente" : d < 0 ? "volta" : "lado";
    app.rota = { tela, id, caminho };
    app.escolhendo = null;
  }
  rotear();

  let fotosAtiva = $derived(app.rota.tela === "fotos" && !app.escolhendo);

  function teclado(e) {
    if (digitando(e)) return;
    if (app.dialogo) { if (e.key === "Escape") { app.dialogo = null; e.preventDefault(); } return; }
    // Janelas de vídeo e música: Esc fecha; as outras teclas não mexem na tela de trás.
    if (app.escolherMusica || app.exportarVideo || app.nomesMusicas) {
      if (e.key === "Escape") {
        e.preventDefault();
        if (app.nomesMusicas) app.nomesMusicas = false;
        else if (app.escolherMusica) app.escolherMusica = null; else app.exportarVideo = null;
      }
      return;
    }
    if (app.ajuda) { if (e.key === "Escape" || e.key === "?") { app.ajuda = false; e.preventDefault(); } return; }
    if (app.visor || app.escolhendo || app.colagem) return;           // eles têm os próprios atalhos
    if (e.key === "?") { app.ajuda = true; e.preventDefault(); return; }
    const g = app.grade;
    if (!g) return;
    const ctrl = e.ctrlKey || e.metaKey;
    const trancada = app.rota.tela === "trancada", com = g.temSelecao();
    let feito = true;
    if (e.key === "Escape" && com) g.limparSelecao();
    else if (ctrl && (e.key === "a" || e.key === "A")) g.selecionarTudo();
    else if (ctrl && (e.key === "+" || e.key === "=")) g.mudarZoom(1);
    else if (ctrl && e.key === "-") g.mudarZoom(-1);
    else if (com && !ctrl && (e.key === "f" || e.key === "F") && !trancada && app.rota.tela !== "lixeira") comSelecao("favoritar");
    else if (com && e.key === "Delete") comSelecao("lixeira");
    else if (com && e.shiftKey && e.key === "A" && !trancada && app.rota.tela !== "lixeira") comSelecao("arquivar");
    else if (com && e.shiftKey && e.key === "D") comSelecao("baixar");
    else {
      feito = false;
      if (["PageDown", "PageUp", "Home", "End", "ArrowDown", "ArrowUp", " "].includes(e.key)) g.focar();
    }
    if (feito) e.preventDefault();
  }

  // O motor lendo fotos novas: as grades se atualizam sozinhas, sem a tela pular.
  let faseAnterior = null;
  async function ciclo() {
    const e = await atualizarMotor();
    if (!e || e.erro) return;
    const fase = e.progresso.fase;
    if (fase !== "parado" || fase !== faseAnterior) app.novidades++;
    faseAnterior = fase;
  }

  // Quantas "Datas para revisar" (o número ao lado do menu).
  let contadorVisto = -1;
  $effect(() => {
    const chave = app.versaoDados * 1000 + Math.floor(app.novidades / 5);
    if (chave === contadorVisto) return;
    contadorVisto = chave;
    api("/api/linha/meses?fonte=revisar").then((r) => (app.revisar = r.total)).catch(() => {});
  });

  // Se o motor fechar, a tela mostra um aviso (em vez de "Failed to fetch" e fotos sem carregar) e volta sozinha
  // quando o motor ligar de novo.
  let motorFechado = $state(false), vigia = null, porAtualizacao = $state(false);
  function quandoMotorCair() {
    if (motorFechado || window.__atualizando) return;   // atualizando: o aviso é outro
    // v0.9.4: havia versão nova e o motor fechou → quase certo que outra janela mandou atualizar.
    porAtualizacao = !!(app.atualizacao && (app.atualizacao.nova || app.atualizacao.estado === "reiniciando"));
    motorFechado = true;
    clearInterval(vigia);
    vigia = setInterval(async () => {
      try {
        const r = await fetch("/api/saude", { cache: "no-store" });
        if (r.ok) { clearInterval(vigia); location.reload(); }
      } catch (e) {}
    }, 2000);
  }
  onMount(() => {
    // Enquanto a janela está aberta, esta conexão fica aberta: é assim que o motor (sem janela preta) sabe
    // que a janela foi fechada e pode desligar sozinho.
    let vida = null;
    try { vida = new EventSource("/api/vida"); } catch (e) {}
    window.addEventListener("beforeunload", () => vida && vida.close());
    window.addEventListener("motor-fora", quandoMotorCair);
    return () => { window.removeEventListener("motor-fora", quandoMotorCair); clearInterval(vigia); };
  });

  onMount(() => {
    api("/api/saude").then((s) => { app.versao = s.versao; app.nome = s.app; document.title = s.app; }).catch(() => {});
    ciclo();
    const a = setInterval(ciclo, 2000);
    const b = setInterval(() => app.novidades++, 30000);
    return () => { clearInterval(a); clearInterval(b); };
  });
</script>

<svelte:window onkeydown={teclado} onhashchange={rotear} />

{#if app.selecionados > 0 && app.grade && !app.escolhendo}
  <BarraSelecao />
{:else}
  <Topo />
{/if}

<div class="layout">
  <Nav />
  <main data-sentido={sentido}>
    <!-- Fotos fica sempre montada (escondida nas outras telas) para não perder o lugar. -->
    <section class="tela" class:oculto={app.rota.tela !== "fotos"}>
      <Grade fonte="fotos" ativa={fotosAtiva} vazioTitulo="Nenhuma foto por aqui ainda"
             vazioTexto={'Adicione as pastas com suas fotos e vídeos em <a href="#/bibliotecas">Meus HDs</a>. Elas aparecem aqui sozinhas, organizadas por data, enquanto o app lê.'} />
    </section>
    {#if app.rota.tela === "inicio"}<section class="tela"><Inicio /></section>{/if}
    {#if app.rota.tela === "privacidade"}<section class="tela"><Privacidade /></section>{/if}
    {#if app.rota.tela === "favoritos"}<section class="tela"><Favoritos /></section>{/if}
    {#if app.rota.tela === "arquivo"}<section class="tela"><Arquivo /></section>{/if}
    {#if app.rota.tela === "arrumar"}<section class="tela"><Arrumar /></section>{/if}
    {#if app.rota.tela === "lixeira"}<section class="tela"><Lixeira /></section>{/if}
    {#if app.rota.tela === "albuns"}<section class="tela"><Albuns /></section>{/if}
    {#if app.rota.tela === "album"}<section class="tela"><Album id={app.rota.id} /></section>{/if}
    {#if app.rota.tela === "bibliotecas"}<section class="tela"><Bibliotecas /></section>{/if}
    {#if app.rota.tela === "datas"}<section class="tela"><Datas /></section>{/if}
    {#if app.rota.tela === "marcadores"}<section class="tela"><Marcadores /></section>{/if}
    {#if app.rota.tela === "marcador"}<section class="tela"><Marcador id={app.rota.id} /></section>{/if}
    {#if app.rota.tela === "momentos"}<section class="tela"><Momentos /></section>{/if}
    {#if app.rota.tela === "momento"}<section class="tela"><Momento id={app.rota.id} /></section>{/if}
    {#if app.rota.tela === "periodo"}<section class="tela"><Periodo id={app.rota.id} /></section>{/if}
    {#if app.rota.tela === "retrospectiva"}<section class="tela"><Retrospectiva ano={app.rota.id} /></section>{/if}
    {#if app.rota.tela === "trancada"}<section class="tela"><Trancada /></section>{/if}
    {#if app.rota.tela === "ferramentas"}<section class="tela"><Ferramentas /></section>{/if}
    {#if app.rota.tela === "copias"}<section class="tela"><Copias hds={app.rota.caminho === "hds"} /></section>{/if}
    {#if app.rota.tela === "iguais"}<section class="tela"><Iguais /></section>{/if}
    {#if app.rota.tela === "colecao"}<section class="tela">{#key app.rota.caminho}<Colecao nome={app.rota.caminho} />{/key}</section>{/if}
    {#if app.rota.tela === "desempenho"}<section class="tela"><Desempenho /></section>{/if}
    {#if app.rota.tela === "recepcao"}<section class="tela"><Recepcao /></section>{/if}
    {#if app.rota.tela === "mapa"}<section class="tela"><Mapa /></section>{/if}
    {#if app.rota.tela === "lugar"}<section class="tela">{#key app.rota.caminho}<Lugar fonte={app.rota.caminho} />{/key}</section>{/if}
    {#if app.rota.tela === "backup"}<section class="tela"><Backup /></section>{/if}
    {#if app.rota.tela === "celular"}<section class="tela"><Celular /></section>{/if}
    {#if app.rota.tela === "busca"}<section class="tela">{#key app.rota.caminho}<Busca q={app.rota.caminho} />{/key}</section>{/if}
    {#if app.rota.tela === "parecidas" && app.rota.id}<section class="tela">{#key app.rota.id}<Busca parecidasDe={+app.rota.id} />{/key}</section>{/if}
    {#if app.rota.tela === "ia"}<section class="tela"><IA /></section>{/if}
    {#if app.rota.tela === "explorar"}<section class="tela"><Explorar /></section>{/if}
    {#if app.rota.tela === "pessoas"}<section class="tela"><Pessoas /></section>{/if}
    {#if app.rota.tela === "pessoa"}<section class="tela">{#key app.rota.id}<Pessoa id={+app.rota.id} />{/key}</section>{/if}
    {#if app.rota.tela === "item"}<section class="tela">{#key app.rota.id}<Item id={+app.rota.id} />{/key}</section>{/if}
    {#if app.rota.tela === "textos"}<section class="tela"><Textos /></section>{/if}
    {#if app.rota.tela === "limpeza"}<section class="tela"><Limpeza /></section>{/if}
    {#if app.rota.tela === "sembackup"}<section class="tela"><SemBackup id={app.rota.id} /></section>{/if}
    {#if app.rota.tela === "pastas" || app.rota.tela === "pasta"}
      <section class="tela"><Pastas bib={app.rota.id} caminho={app.rota.caminho} tudo={app.rota.tela === "pasta"} /></section>
    {/if}
  </main>
</div>

{#if app.escolhendo}<EscolherFotos />{/if}
{#if app.visor}<Visor />{/if}
{#if app.dialogo && app.dialogo.tipo === "album"}<DialogoAlbum />{/if}
{#if app.dialogo && app.dialogo.tipo === "confirmar"}<Confirmar />{/if}
{#if app.dialogo && app.dialogo.tipo === "data"}<DialogoData />{/if}
{#if app.apresentacao}<Apresentacao />{/if}
{#if app.exportarVideo}<ExportarVideo />{/if}
{#if app.escolherMusica}<EscolherMusica />{/if}
{#if app.nomesMusicas}<NomesMusicas />{/if}
<Atualizacao />
{#if app.dialogo && app.dialogo.tipo === "pessoa"}<DialogoPessoa />{/if}
{#if app.dialogo && app.dialogo.tipo === "item"}<DialogoItem />{/if}
{#if app.dialogo && app.dialogo.tipo === "pasta-trancada"}<DialogoPastaTrancada />{/if}
{#if app.dialogo && app.dialogo.tipo === "marcador"}<DialogoMarcador />{/if}
{#if app.dialogo && app.dialogo.tipo === "lugar"}<DialogoLugar />{/if}
{#if app.editor}{#key app.editor.id}<Editor />{/key}{/if}
{#if app.colagem}<Colagem />{/if}
{#if app.ajuda}<Ajuda />{/if}
<Aviso />
{#if motorFechado}
  <div class="motor-fechado" role="alertdialog" aria-live="assertive">
    <div class="caixa-motor">
      {#if porAtualizacao}
      <h2>Atualizando o Álbum…</h2>
      <p>O app está trocando para a versão nova e reabre sozinho em instantes — não precisa fazer nada.</p>
      <div class="meta">Esperando o app voltar…</div>
      {:else}
      <h2>O motor do app está fechado</h2>
      <p>A janela preta do Álbum foi fechada (ou o PC suspendeu). Sem ela não dá para abrir fotos nem salvar nada.</p>
      <p><b>Abra o Álbum de novo</b> (o atalho ou o <code>iniciar.bat</code>). Esta tela volta sozinha quando ele ligar.</p>
      <div class="meta">Procurando o motor…</div>
      {/if}
    </div>
  </div>
{/if}
