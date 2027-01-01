<script>
  import Icone from "./Icone.svelte";
  import { app, atualizarMotor, ir, avisar } from "../lib/estado.svelte.js";
  import { api, patch } from "../lib/api.js";

  // A busca mostra o texto procurado enquanto a tela de resultados está aberta.
  let texto = $state(""), campo = $state(null), espera = null;
  $effect(() => {
    const t = app.rota.tela === "busca" ? app.rota.caminho : "";
    // Você continuou escrevendo enquanto a busca abria: não apaga o que já está na caixa.
    if (campo && document.activeElement === campo && espera) return;
    texto = t;
  });
  // v0.11.0: em Explorar e nos resultados a busca acompanha o que você escreve. Apagou tudo: volta para Explorar.
  function buscar(q) {
    clearTimeout(espera); espera = null;
    if (q && !(app.rota.tela === "busca" && app.rota.caminho === q)) ir("busca/" + encodeURIComponent(q));
  }
  function escreveu() {
    clearTimeout(espera); espera = null;
    const q = texto.trim();
    if (!q) { if (app.rota.tela === "busca") ir("explorar"); return; }
    if (q.length >= 3 && (app.rota.tela === "busca" || app.rota.tela === "explorar")) espera = setTimeout(() => buscar(texto.trim()), 800);
  }
  function limparBusca() { texto = ""; escreveu(); campo && campo.focus(); }
  const preparar = () => { api("/api/busca/preparar", { method: "POST" }).catch(() => {}); };
  import { ESPERA, falta, NOMES, numero } from "../lib/util.js";

  // Pílula do motor: só aparece quando o app está trabalhando.
  let pilula = $derived.by(() => {
    const e = app.motor;
    if (!e) return null;
    if (e.erro) return "Sem contato com o app";
    const p = e.progresso;
    if (e.pausado) return "Pausado";
    if (p.fase === "parado") return null;
    let t = ESPERA[e.espera] || NOMES.fase[p.fase] || p.fase;
    if (["processando", "miniaturas", "videos", "relendo", "ia", "rostos", "texto", "detalhes", "de_perto", "reforco", "iguais", "aprimorar"].includes(p.fase) && p.total) t += ` — ${Math.floor((p.feitos / p.total) * 100)}%`;
    const pr = e.previsao;
    if (pr && pr.segundos != null && pr.segundos >= 60 && !pr.parado) t += ` · falta ~${falta(pr.segundos)}`;
    return t;
  });

  // v0.17.1: com um jogo aberto, quem decide é você. Parado: "Continuar". Trabalhando junto: "Dar a vez".
  let comJogo = $derived.by(() => {
    const e = app.motor;
    if (!e || e.erro || e.pausado || !e.com_jogo) return null;
    if (e.espera === "jogo") return { nome: "Continuar", dica: "Trabalhar mesmo com o jogo ou programa aberto", valor: true };
    if (e.com_jogo.continuar && e.com_jogo.ocupado && e.progresso.fase !== "parado") return { nome: "Dar a vez", dica: "Parar o trabalho pesado enquanto o jogo ou programa estiver aberto", valor: false };
    return null;
  });
  async function mudarComJogo(valor) {
    try {
      await patch("/api/desempenho", { continuar: valor });
      avisar(valor ? "O app continua trabalhando com o jogo aberto" : "O app para enquanto o jogo estiver aberto");
      setTimeout(atualizarMotor, 1200);
    } catch (e) { avisar(e.message); }
  }

  // Botão "Atualizar": HDs novos, ler tudo de novo, tentar outra vez os arquivos que deram erro.
  let atualizando = $state(false);
  async function atualizar() {
    if (atualizando) return;
    atualizando = true;
    try {
      const r = await api("/api/atualizar", { method: "POST" });
      const partes = [];
      if (r.hds_novos) partes.push(`${r.hds_novos} HD(s) novo(s)`);
      partes.push(r.varrendo ? `procurando fotos novas em ${r.varrendo} pasta(s)/HD(s)` : "nenhuma pasta ou HD do álbum conectado");
      if (r.tentar_de_novo) partes.push(`tentando de novo ${numero(r.tentar_de_novo)} arquivo(s) que deram erro`);
      avisar("Procurando fotos novas: " + partes.join(" · ") + ". O andamento aparece aqui em cima.");
      // v0.9.4: se há versão nova do app, este botão também traz o aviso de atualizar de volta.
      if (app.atualizacao && app.atualizacao.nova) window.dispatchEvent(new Event("mostrar-atualizacao"));
    } catch (e) {
      avisar(e.message);
    } finally {
      setTimeout(() => (atualizando = false), 3000);
    }
  }

  function tema() {
    const novo = document.documentElement.dataset.tema === "claro" ? "escuro" : "claro";
    document.documentElement.dataset.tema = novo;
    try { localStorage.setItem("tema", novo); } catch (e) {}
  }
</script>

<header class="topo">
  <div class="logo"><img class="marca-img" src="/web/icone.svg" alt="" />{app.nome || "Álbum"}</div>
  <form class="busca" role="search" onsubmit={(e) => { e.preventDefault(); buscar(texto.trim()); }}>
    <Icone nome="busca" tamanho={20} />
    <input bind:this={campo} bind:value={texto} oninput={escreveu} onfocus={preparar} placeholder="Pesquisar nas suas fotos — ex.: praia, bolo, cachorro" aria-label="Pesquisar nas fotos"
           onkeydown={(e) => { if (e.key === "Escape") { limparBusca(); e.currentTarget.blur(); } }} />
    {#if texto}<button type="button" class="icone pequeno" title="Limpar" onclick={limparBusca}><Icone nome="fechar" tamanho={18} /></button>{/if}
  </form>
  <div class="espaco"></div>
  {#if pilula}
    <a class="pilula" href="#/bibliotecas" title="Ver o que o app está fazendo"><span class="ponto"></span><span>{pilula}</span></a>
    {#if comJogo}<button class="btn sec pequeno com-jogo" title={comJogo.dica} onclick={() => mudarComJogo(comJogo.valor)}><Icone nome="jogo" tamanho={18} />{comJogo.nome}</button>{/if}
  {/if}
  {#if app.grade}
    <button class="icone" title="Fotos menores (Ctrl −)" disabled={app.zoom.nivel === 0} onclick={() => app.grade.mudarZoom(-1)}><Icone nome="afastar" /></button>
    <button class="icone" title="Fotos maiores (Ctrl +)" disabled={app.zoom.nivel === app.zoom.max} onclick={() => app.grade.mudarZoom(1)}><Icone nome="aproximar" /></button>
  {/if}
  <button class="icone" class:girando={atualizando} title="Procurar fotos novas em todos os HDs (para atualizar o app, use o aviso de versão nova ou Ferramentas → Atualizações)" onclick={atualizar}><Icone nome="atualizar" /></button>
  <button class="icone" title="Tema claro/escuro" onclick={tema}><Icone nome="tema" /></button>
  <button class="icone" title="Atalhos do teclado (?)" onclick={() => (app.ajuda = true)}><Icone nome="ajuda" /></button>
</header>
