<script>
  // Meus HDs: os discos, as pastas de cada um e o que o app está fazendo agora (v0.17.0: antes eram duas telas).
  import { onDestroy, onMount } from "svelte";
  import { api, apagar, patch, post } from "../lib/api.js";
  import { app, atualizarMotor, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { duracao, falta, NOMES, numero, prontoAs, tamanho } from "../lib/util.js";
  import Icone from "../componentes/Icone.svelte";

  let bibs = $state([]), resumo = $state(null), midias = $state([]), problemas = $state([]);
  let programas = $state({ pastas: [], total_imagens: 0 }), verProgramas = $state(false);
  let seletor = $state(null);   // { caminho, pai, pastas }
  let opcoes = $state(null);    // { bib, nome, pastas: [...], ignorar, minutos, navegando: {dados} }
  let timer;
  let saude = $state(null), unidades = $state(null);
  const tipos = { interno: "HD interno", removivel: "HD externo / pendrive", rede: "Rede", desconhecido: "Unidade" };
  async function carregarDiscos() {
    try { [saude, unidades] = await Promise.all([api("/api/saude"), api("/api/unidades")]); } catch (e) { avisar(e.message); }
  }
  // Primeiro os que já estão no álbum. Pasta de um disco que o Windows não mostra mais continua na lista.
  const discos = $derived([...(unidades || [])].sort((a, b) => (b.bibliotecas ? 1 : 0) - (a.bibliotecas ? 1 : 0) || (b.conectada ? 1 : 0) - (a.conectada ? 1 : 0)));
  const soltas = $derived(unidades ? bibs.filter((b) => !unidades.some((u) => u.serial === b.serial)) : []);
  const nomeDe = (u) => `${u.apelido || u.rotulo || "Disco"}${u.conectada && u.letra ? ` (${u.letra}:)` : ""}`;

  function discoInteiro(u) {
    let texto = "O app vai ler o disco inteiro e juntar as fotos e vídeos dele na mesma linha do tempo dos outros HDs. "
      + "Pastas do Windows, de programas e de jogos são puladas. Foto repetida entre HDs aparece uma vez só. Nada é alterado no disco.";
    if (u.bibliotecas) texto += `\n\nAs ${u.bibliotecas} pasta(s) deste disco que já estão no álbum passam a fazer parte do disco inteiro, sem perder nada (favoritos, álbuns e o que já foi lido continuam).`;
    if (u.sistema) texto += "\n\nAtenção: este é o disco do Windows. Ele costuma ter imagens de programas e downloads que não são fotos suas; se preferir, escolha só as pastas dele.";
    app.dialogo = {
      tipo: "confirmar", titulo: `Adicionar ${nomeDe(u)} inteiro ao álbum?`, texto, botao: "Adicionar e analisar",
      aoConfirmar: async () => {
        await post(`/api/unidades/${encodeURIComponent(u.serial)}/disco-inteiro`);
        avisar(`${nomeDe(u)} entrou no álbum. A análise aparece aqui em cima.`, { ms: 6000 });
        atualizarMotor(); carregarDiscos(); carregar();
      },
    };
  }

  async function tirarDoAlbum(u) {
    try {
      const p = await post(`/api/unidades/${encodeURIComponent(u.serial)}/tirar-do-album`, { confirmar: false });
      let texto = `Sai do álbum: ${p.pastas.join(", ")}.\n\n`;
      texto += p.somem ? `${numero(p.somem)} foto(s) e vídeo(s) que só estão no álbum por este disco deixam de aparecer (as cópias de backup delas, se houver, continuam guardadas).` : "Nenhuma foto some: todas também estão em outro HD do álbum.";
      if (p.continuam) texto += ` ${numero(p.continuam)} continuam, porque também estão em outro HD.`;
      texto += "\n\nNADA é apagado do disco, e os outros HDs e pastas não mudam. Se você adicionar o disco de novo, favoritos e álbuns voltam.";
      app.dialogo = {
        tipo: "confirmar", titulo: `Tirar ${nomeDe(u)} do álbum?`, texto, botao: "Tirar do álbum", perigo: true,
        aoConfirmar: async () => {
          await post(`/api/unidades/${encodeURIComponent(u.serial)}/tirar-do-album`, { confirmar: true });
          avisar(`${nomeDe(u)} saiu do álbum`); dadosMudaram(); app.novidades++; carregarDiscos(); carregar();
        },
      };
    } catch (e) { avisar(e.message); }
  }

  async function carregar() {
    try {
      [bibs, resumo, midias, problemas, programas] = await Promise.all([
        api("/api/bibliotecas"), api("/api/midias/resumo"), api("/api/midias?limite=60&ordem=recentes"), api("/api/arquivos/problemas"),
        api("/api/pastas-programa").catch(() => ({ pastas: [], total_imagens: 0 })),
      ]);
    } catch (e) { console.warn(e); }
  }
  onMount(() => {
    carregar(); carregarDiscos();
    timer = setInterval(() => { const e = app.motor; if (e && !e.erro && (e.progresso.fase !== "parado" || e.arquivos_pendentes)) carregar(); }, 3000);
  });
  onDestroy(() => clearInterval(timer));

  // Pastas de jogo/programa (v0.8.1)
  async function liberarPrograma(p) {
    try {
      const r = await post("/api/pastas-programa/liberar", { unidade_id: p.unidade_id, caminho: p.caminho_relativo });
      avisar(`"${p.caminho_relativo.split("/").pop()}" volta para o álbum${r.voltam ? ` (${numero(r.voltam)} imagens)` : ""}. O app vai lendo em segundo plano.`);
      carregar();
    } catch (e) { avisar(e.message); }
  }
  async function ignorarPrograma(p) {
    try {
      await post("/api/pastas-programa/ignorar", { unidade_id: p.unidade_id, caminho: p.caminho_relativo });
      avisar(`"${p.caminho_relativo.split("/").pop()}" volta a ser ignorada (jogo/programa).`);
      carregar();
    } catch (e) { avisar(e.message); }
  }

  const ORDEM = ["varrendo", "processando", "miniaturas", "videos"];
  let motor = $derived.by(() => {
    const e = app.motor;
    if (!e) return { titulo: "Motor", pct: 0, atual: "" };
    if (e.erro) return { titulo: "Sem contato com o motor do app", pct: 0, atual: "", erro: true };
    const p = e.progresso, pr = e.previsao || { etapas: [] };
    let titulo = NOMES.fase[e.pausado ? "pausado" : p.fase] || p.fase;
    if (!e.exiftool_ok) titulo = "ExifTool não encontrado: leitura parada";
    const comTotal = ["processando", "miniaturas", "videos", "relendo", "ia", "rostos", "texto", "detalhes", "de_perto", "reforco", "iguais"].includes(p.fase) && p.total;
    const trabalhando = p.fase !== "parado" || e.arquivos_pendentes > 0;
    if (p.fase === "parado" && e.arquivos_pendentes) titulo = `${numero(e.arquivos_pendentes)} arquivo(s) aguardando (HD desconectado?)`;
    // As 4 etapas, com o que já foi feito em cada uma.
    const atualIdx = ORDEM.indexOf(p.fase);
    const etapas = ORDEM.map((fase, i) => {
      const x = pr.etapas.find((y) => y.fase === fase);
      const ativa = fase === p.fase;
      let estado = ativa ? "atual" : (i < atualIdx || !x || !x.total ? "feita" : "falta");
      if (atualIdx < 0 && x && x.total) estado = "falta";
      let texto = "";
      if (fase === "varrendo") texto = ativa ? `${numero(p.feitos)} encontrados${x && x.total ? " de ~" + numero(x.total) : ""}` : "";
      else if (ativa && p.total) texto = `${numero(p.feitos)} de ${numero(p.total)}`;
      else if (x && x.total) texto = `${numero(x.total)} na fila`;
      return { fase, nome: NOMES.etapa[fase], estado, texto };
    });
    let previsao = "";
    if (e.pausado) previsao = "Pausado. Clique em Retomar para continuar.";
    else if (e.tela_cheia) previsao = ({ video: "Esperando o vídeo terminar.", varinha: "Aprimorando a foto que você pediu.", teste: "Esperando o teste de desempenho." })[e.espera] || "Outro programa está usando o PC.";
    else if (pr.contando) previsao = "Calculando quanto falta… (primeiro o app conta os arquivos)";
    else if (pr.segundos != null && trabalhando) {
      previsao = pr.segundos < 60 ? "Termina em menos de 1 minuto" : `Termina em ~${falta(pr.segundos)} · ${prontoAs(pr.segundos)}`;
    }
    const ritmo = pr.ritmo && pr.ritmo[p.fase];
    const unidade = { varrendo: "arquivos/s", processando: "arquivos/s", miniaturas: "miniaturas/s", relendo: "fotos/s", ia: "fotos/s", rostos: "fotos/s", texto: "fotos/s" }[p.fase];
    return {
      titulo, previsao, etapas, trabalhando, biblioteca: p.fase !== "parado" ? p.biblioteca : null,
      pct: comTotal ? (p.feitos / p.total) * 100 : (p.fase === "parado" ? 100 : 0),
      indeterminado: p.fase === "varrendo",
      ritmo: ritmo && unidade && p.fase !== "parado" ? `≈ ${ritmo.toLocaleString("pt-BR", { maximumFractionDigits: ritmo < 10 ? 1 : 0 })} ${unidade}`
        : (p.fase === "videos" && ritmo ? `≈ ${Math.round(1 / ritmo)} s por vídeo` : ""),
      atual: p.fase !== "parado" ? (p.atual || "") : (e.ultimo_erro ? "Último erro: " + e.ultimo_erro : ""),
      pausado: e.pausado,
    };
  });

  async function pausar() { await post(motor.pausado ? "/api/motor/retomar" : "/api/motor/pausar"); atualizarMotor(); }
  async function varrer(b) { await post(`/api/bibliotecas/${b.id}/varrer`); atualizarMotor(); }
  function remover(b) {
    app.dialogo = {
      tipo: "confirmar", titulo: `Remover a pasta "${b.nome}" do app?`, botao: "Remover do app", perigo: true,
      texto: "NADA será apagado do seu HD. O que você organizou fica guardado e volta se você adicionar a pasta de novo.",
      aoConfirmar: async () => { await apagar(`/api/bibliotecas/${b.id}`); carregar(); carregarDiscos(); app.novidades++; },
    };
  }
  async function abrirSeletor(caminho) {
    try { seletor = await api("/api/explorar?caminho=" + encodeURIComponent(caminho || "")); }
    catch (e) { avisar(e.message); }
  }
  async function usarPasta() {
    try { await post("/api/bibliotecas", { caminho: seletor.caminho }); seletor = null; carregar(); carregarDiscos(); atualizarMotor(); }
    catch (e) { avisar(e.message, { ms: 6000 }); }
  }
  // ------------------------------------------------------------------ opções de uma biblioteca
  function abrirOpcoes(b) {
    opcoes = { bib: b, nome: b.nome, pastas: [...(b.pastas_excluidas || [])], ignorar: !!b.ignorar_videos_min,
               minutos: b.ignorar_videos_min || 30, navegando: null };
  }
  async function navegar(caminho) {
    try { opcoes.navegando = await api(`/api/pastas?biblioteca=${opcoes.bib.id}&caminho=${encodeURIComponent(caminho || "")}`); }
    catch (e) { avisar(e.message); }
  }
  function naBiblioteca(caminho) {
    const base = (opcoes.bib.caminho_relativo || "").replace(/^\/+|\/+$/g, "");
    return base ? caminho.slice(base.length + 1) : caminho;
  }
  function excluirPasta(caminho) {
    const rel = naBiblioteca(caminho);
    if (rel && !opcoes.pastas.includes(rel)) opcoes.pastas = [...opcoes.pastas, rel];
    opcoes.navegando = null;
  }
  async function salvarOpcoes() {
    try {
      await patch(`/api/bibliotecas/${opcoes.bib.id}`, {
        nome: opcoes.nome, pastas_excluidas: opcoes.pastas,
        ignorar_videos_min: opcoes.ignorar ? Math.max(1, +opcoes.minutos || 30) : 0,
      });
      opcoes = null; avisar("Opções salvas"); carregar(); app.novidades++; app.versaoDados++; atualizarMotor();
    } catch (e) { avisar(e.message, { ms: 6000 }); }
  }

  const local = (b) => `${b.conectada ? b.ultima_letra + ":" : (b.unidade_apelido || b.unidade_rotulo || "HD")}\\${(b.caminho_relativo || "").replaceAll("/", "\\")}`;
  const dataTexto = (m) => m.precisao_data === "dia" ? (m.data_local || "").slice(0, 10) + " (só o dia)" : (m.data_local || "—").replace("T", " ");
</script>

{#snippet pasta(b)}
  {@const a = b.arquivos || {}}
  <div class="pasta-disco">
    <Icone nome="pastaFechada" tamanho={22} />
    <div>
      <div>{b.nome}</div>
      <div class="meta">{local(b)}</div>
      <div class="meta">{numero(a.ok || 0)} lidos{#if a.pendente} · {numero(a.pendente)} aguardando{/if}{#if a.erro} · <span class="erro">{numero(a.erro)} com erro</span>{/if}{#if a.ausente}{" · "}{numero(a.ausente)} sumidos{/if}{#if (b.pastas_excluidas || []).length} · {b.pastas_excluidas.length} pasta(s) fora do app{/if}{#if b.ignorar_videos_min} · ignora vídeos com mais de {b.ignorar_videos_min} min{/if}</div>
      {#if b.ultima && b.ultima.mensagem}<div class="meta" style="color:var(--alerta)">{b.ultima.mensagem}</div>{/if}
      {#if b.ultima && b.ultima.pastas_sem_acesso}<div class="meta" style="color:var(--alerta)">{b.ultima.pastas_sem_acesso} pasta(s) sem permissão de leitura (comum em HD que veio de outro PC).
        Para liberar, rode o <b>liberar_pasta.bat</b> (pasta do app) com o caminho da pasta.</div>{/if}
    </div>
    <div class="acoes">
      <button class="btn sec" onclick={() => varrer(b)}>Procurar de novo</button>
      <button class="btn sec" onclick={() => abrirOpcoes(b)}>Opções</button>
      <button class="icone" title="Tirar esta pasta do app (nada é apagado do HD)" onclick={() => remover(b)}><Icone nome="fechar" tamanho={20} /></button>
    </div>
  </div>
{/snippet}

<div class="tela-pagina" style="position:absolute;inset:0">
  <div class="linha-topo">
    <div>
      <div style="display:flex;align-items:center;gap:8px"><button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button><h1 style="margin:0">Meus HDs</h1></div>
      <p class="sub" style="margin-top:8px">O app só <b>lê</b> os seus HDs. Cada um entra e sai do álbum sem mexer nos outros.</p>
    </div>
    <button class="btn" onclick={() => abrirSeletor("")}>+ Adicionar pasta</button>
  </div>

  <div class="cartao motor-novo" class:ativo={motor.trabalhando && !motor.pausado}>
    <div class="m-topo">
      <span class="ponto-status" class:erro={motor.erro}></span>
      <div class="m-titulo">
        <h3>{#if motor.erro}<span class="erro">{motor.titulo}</span>{:else}{motor.titulo}{/if}
          {#if motor.biblioteca}<span class="etiq">{motor.biblioteca}</span>{/if}</h3>
        {#if motor.previsao}<div class="m-previsao">{motor.previsao}</div>{/if}
      </div>
      <button class="btn sec" onclick={pausar}>{motor.pausado ? "Retomar" : "Pausar"}</button>
    </div>
    {#if motor.trabalhando && motor.etapas}
      <div class="progresso grande" class:indeterminado={motor.indeterminado}><div style="width:{motor.pct.toFixed(1)}%"></div></div>
      <div class="m-etapas">
        {#each motor.etapas as et, i (et.fase)}
          <div class="m-etapa {et.estado}">
            <span class="bola">{#if et.estado === "feita"}<Icone nome="check" tamanho={14} />{:else}{i + 1}{/if}</span>
            <div><div class="nome">{et.nome}</div>{#if et.texto}<div class="meta">{et.texto}</div>{/if}</div>
          </div>
        {/each}
      </div>
      <div class="m-rodape-motor"><span class="atual" title={motor.atual}>{motor.atual}</span>{#if motor.ritmo}<span class="ritmo">{motor.ritmo}</span>{/if}</div>
    {:else if motor.atual}
      <div class="atual" style="margin-top:6px">{motor.atual}</div>
    {/if}
  </div>

  <div style="margin-top:22px">
    {#if !unidades}<div class="meta">Procurando os HDs…</div>{/if}
    {#each discos as u (u.serial)}
      {@const usado = u.tamanho_total && u.livre != null ? 1 - u.livre / u.tamanho_total : null}
      {@const dela = bibs.filter((b) => b.serial === u.serial)}
      <div class="disco">
        <div class="disco-topo">
          <div class="anel-disco" title={usado != null ? "Espaço usado" : "HD desconectado"}>
            <svg viewBox="0 0 64 64"><circle cx="32" cy="32" r="28" />{#if usado != null}<circle class="uso" class:cheio={usado > .9} cx="32" cy="32" r="28" stroke-dasharray="176" stroke-dashoffset={176 * (1 - usado)} />{/if}</svg>
            {#if usado != null}{Math.round(usado * 100)}%{:else}<Icone nome="hd" tamanho={24} />{/if}
          </div>
          <div class="disco-info">
            <h3>{nomeDe(u)} {#if !u.conectada}<span class="etiq off">desconectado</span>{/if}{#if u.disco_inteiro}<span class="etiq ok">disco inteiro no álbum</span>{/if}{#if u.e_destino_backup}<span class="etiq backup">backup · {numero(u.copias_backup)} cópias</span>{/if}</h3>
            <div class="meta">{tipos[u.tipo] || "Unidade"}{u.sistema ? " · disco do Windows" : ""} · {u.livre != null ? `${tamanho(u.livre)} livres de ` : ""}{tamanho(u.tamanho_total)}{#if !u.conectada && u.ultima_letra} · visto por último como {u.ultima_letra}:{/if}</div>
            {#if u.fotos}<div class="meta">{numero(u.fotos)} fotos e vídeos · {numero(u.so_aqui)} só existem neste disco</div>{/if}
          </div>
          <div class="acoes">
            {#if u.conectada && !u.disco_inteiro}<button class="btn" class:sec={u.bibliotecas} onclick={() => discoInteiro(u)}>{u.bibliotecas ? "Usar o disco inteiro" : "Adicionar o disco inteiro"}</button>{/if}
            {#if u.conectada && !u.bibliotecas}<button class="btn sec" onclick={() => abrirSeletor(u.raiz || "")}>Escolher pastas</button>{/if}
            {#if u.bibliotecas}<button class="btn sec perigo" onclick={() => tirarDoAlbum(u)}>Tirar do álbum</button>{/if}
          </div>
        </div>
        {#if dela.length}<div class="pastas-disco">{#each dela as b (b.id)}{@render pasta(b)}{/each}</div>{/if}
      </div>
    {/each}
    {#if soltas.length}<div class="disco">{#each soltas as b (b.id)}{@render pasta(b)}{/each}</div>{/if}
  </div>

  {#if programas.pastas.length}
    <h2>Pastas de jogo ou programa</h2>
    <div class="cartao">
      <div class="meta">O app reconheceu {programas.pastas.filter((p) => !p.liberada).length} pasta(s) de jogo ou programa pela
        "assinatura" delas (ex.: jogos de história, programas com .exe e .dll, pacotes de site). As imagens delas
        ({numero(programas.total_imagens)}) <b>não entram no álbum</b> — nada foi apagado do HD. Favoritos, álbuns e
        fotos com descrição continuam. Se alguma for de fotos de verdade, clique em <b>Isso é foto</b>.</div>
      <button class="btn sec" style="margin-top:10px" onclick={() => (verProgramas = !verProgramas)}>
        {verProgramas ? "Esconder a lista" : "Ver as pastas"}</button>
      {#if verProgramas}
        <table class="tabela-programas" style="margin-top:10px">
          <tbody>
            {#each programas.pastas as p (p.unidade_id + p.caminho_relativo)}
              <tr class:liberada={p.liberada}>
                <td><div>{p.caminho_relativo.split("/").pop()}</div>
                  <div class="meta">{p.letra ? p.letra + ":\\" : p.hd + " · "}{p.caminho_relativo.replaceAll("/", "\\")}</div></td>
                <td class="meta">{p.tipo}</td>
                <td class="meta">{p.liberada ? "no álbum (você liberou)" : `${numero(p.imagens)} imagens fora do álbum`}</td>
                <td>{#if p.liberada}<button class="btn sec" onclick={() => ignorarPrograma(p)}>Ignorar de novo</button>
                  {:else}<button class="btn sec" onclick={() => liberarPrograma(p)}>Isso é foto, mostrar de novo</button>{/if}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      {/if}
    </div>
  {/if}

  <details class="detalhes-hds"><summary>Detalhes: números da leitura, últimos arquivos e problemas</summary>
  {#if resumo}
    <h2>Resumo</h2>
    <div class="numeros">
      {#each [["fotos", resumo.por_tipo.foto], ["vídeos", resumo.por_tipo.video],
              ...Object.entries(resumo.por_origem).map(([k, v]) => ["origem: " + (NOMES.origem[k] || k), v]),
              ["com cópia em outro lugar", resumo.midias_com_copias], ["datas para revisar", resumo.datas_para_revisar],
              ["arquivos com erro", resumo.arquivos.erro], ["arquivos sumidos", resumo.arquivos.ausente],
              ["com miniatura", resumo.miniaturas.ok], ["miniaturas na fila", resumo.miniaturas.pendente],
              ["miniaturas com erro", resumo.miniaturas.erro], ["vídeos convertidos p/ o app", resumo.videos.ok],
              ["Live Photos", resumo.live_photos], ["pares RAW+JPG", resumo.pilhas]] as [rotulo, valor]}
        <div class="numero"><b>{numero(valor)}</b><span>{rotulo}</span></div>
      {/each}
    </div>
  {/if}

  <h2>Últimas mídias lidas</h2>
  <div class="tabela"><table>
    <thead><tr><th></th><th>Arquivo</th><th>Data</th><th>Data veio de</th><th>Origem</th><th>Tipo</th><th>Tamanho</th><th>Cópias</th></tr></thead>
    <tbody>
      {#if !midias.length}<tr><td colspan="8" class="vazio">Nada lido ainda.</td></tr>{/if}
      {#each midias as m (m.id)}
        <tr>
          <td>{#if m.miniatura_status === "ok"}<img src="/api/midias/{m.id}/miniatura" alt="" style="width:40px;height:40px;object-fit:cover;border-radius:4px;display:block" />
              {:else}<div style="width:40px;height:40px;border-radius:4px;background:{m.cor_media || 'var(--painel2)'}"></div>{/if}</td>
          <td class="nome" title={m.caminho}>{m.caminho}</td>
          <td>{dataTexto(m)}</td>
          <td><span class="conf">{m.confianca_data}%</span> {NOMES.origem_data[m.origem_data] || m.origem_data}</td>
          <td>{NOMES.origem[m.origem] || m.origem}</td>
          <td>{NOMES.tipo[m.tipo]}{m.duracao_ms ? " · " + duracao(m.duracao_ms) : ""}</td>
          <td>{m.largura ? `${m.largura}×${m.altura}` : ""} · {tamanho(m.tamanho)}</td>
          <td>{m.copias}</td>
        </tr>
      {/each}
    </tbody>
  </table></div>

  <h2>Arquivos com problema ou sumidos</h2>
  <div class="tabela"><table>
    <thead><tr><th>Arquivo</th><th>Situação</th><th>Detalhe</th></tr></thead>
    <tbody>
      {#if !problemas.length}<tr><td colspan="3" class="vazio">Nenhum.</td></tr>{/if}
      {#each problemas as p}
        <tr><td class="nome" title={p.caminho_relativo}>{p.caminho_relativo}</td>
          <td><span class="etiq {p.status === 'ausente' ? 'off' : 'erro'}">{NOMES.status[p.status] || p.status}</span></td>
          <td class="meta">{p.erro || (p.status === "ausente" ? "O arquivo não está mais nesse lugar. A foto continua guardada no app." : "")}</td></tr>
      {/each}
    </tbody>
  </table></div>
  {#if saude}
    <h2>Sistema</h2>
    <div class="meta">Banco de dados: versão {saude.versao_banco} · ExifTool: {saude.exiftool || "não encontrado"} · FFmpeg: {saude.ffmpeg || "não encontrado"}<br />
      Pasta de dados do app: {saude.pasta_dados}<br />Pasta de miniaturas: {saude.pasta_miniaturas}<br />
      {#each unidades || [] as u}{nomeDe(u)}: número de série {u.serial}<br />{/each}</div>
  {/if}
  </details>
</div>

{#if opcoes}
  <div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) opcoes = null; }}>
    <div class="modal" style="width:min(600px,94vw)" role="dialog" aria-modal="true">
      <div class="m-cab"><h3>Opções da biblioteca</h3><div class="caminho">{local(opcoes.bib)} · nada no HD é alterado</div></div>
      <div class="corpo-opcoes">
        <label class="rotulo">Nome<input class="campo" bind:value={opcoes.nome} /></label>

        <div class="rotulo">Pastas que o app não lê</div>
        <p class="meta" style="margin:0 0 8px">As fotos dessas pastas saem do app (o que você organizou fica guardado e volta se você tirar a pasta desta lista).
          Outra forma: crie um arquivo vazio chamado <code>.appfotos-ignorar</code> dentro da pasta.</p>
        {#each opcoes.pastas as p, i (p)}
          <div class="linha-excluida"><Icone nome="pastaFechada" tamanho={18} /><span>{p}</span>
            <button class="icone pequeno" title="Voltar a ler esta pasta" onclick={() => (opcoes.pastas = opcoes.pastas.filter((_, j) => j !== i))}><Icone nome="fechar" tamanho={18} /></button></div>
        {/each}
        {#if opcoes.navegando}
          <div class="navegar-pastas">
            <div class="meta">{opcoes.navegando.trilha.map((t) => t.nome).join(" › ")}</div>
            <div class="lista">
              {#if opcoes.navegando.trilha.length > 1}
                <div role="button" tabindex="0" onclick={() => navegar(opcoes.navegando.trilha[opcoes.navegando.trilha.length - 2].caminho)} onkeydown={() => {}}>⬑ Voltar</div>
              {/if}
              {#each opcoes.navegando.pastas as p (p.caminho)}
                <div class="pasta-escolha"><span role="button" tabindex="0" onclick={() => navegar(p.caminho)} onkeydown={() => {}}>📁 {p.nome} <span class="meta">({numero(p.quantidade)})</span></span>
                  <button class="btn sec" onclick={() => excluirPasta(p.caminho)}>Não ler</button></div>
              {/each}
              {#if !opcoes.navegando.pastas.length}<div class="meta" style="cursor:default">Sem subpastas com fotos.</div>{/if}
            </div>
          </div>
        {:else}
          <button class="btn sec" onclick={() => navegar(opcoes.bib.caminho_relativo || "")}><Icone nome="adicionar" tamanho={18} />Escolher pasta…</button>
        {/if}

        <div class="rotulo" style="margin-top:18px">Vídeos longos</div>
        <label class="marcar-opcao"><input type="checkbox" bind:checked={opcoes.ignorar} />
          Não ler vídeos com mais de <input class="campo mini-num" type="number" min="1" bind:value={opcoes.minutos} disabled={!opcoes.ignorar} /> minutos</label>
        <p class="meta" style="margin:4px 0 0">Útil para pastas com filmes ou gravações longas que não são “fotos”. Desligado, o app mostra todos (os episódios de séries viram álbuns sozinhos).</p>
      </div>
      <div class="m-rodape">
        <button class="btn sec" onclick={() => (opcoes = null)}>Cancelar</button>
        <button class="btn" onclick={salvarOpcoes}>Salvar</button>
      </div>
    </div>
  </div>
{/if}

{#if seletor}
  <div class="modal-fundo" role="presentation">
    <div class="modal" role="dialog" aria-modal="true">
      <div class="m-cab"><h3>Escolha a pasta com suas fotos e vídeos</h3><div class="caminho">{seletor.caminho || "Escolha uma unidade"}</div></div>
      <div class="lista">
        {#if seletor.pai !== null}<div role="button" tabindex="0" onclick={() => abrirSeletor(seletor.pai)} onkeydown={() => {}}>⬑ Voltar</div>{/if}
        {#each seletor.pastas as p}<div role="button" tabindex="0" onclick={() => abrirSeletor(p.caminho)} onkeydown={() => {}}>📁 {p.nome}</div>{/each}
        {#if !seletor.pastas.length}<div class="meta" style="cursor:default">Sem subpastas.</div>{/if}
      </div>
      <div class="m-rodape">
        <button class="btn sec" onclick={() => (seletor = null)}>Cancelar</button>
        <button class="btn" disabled={!seletor.caminho} onclick={usarPasta}>Usar esta pasta</button>
      </div>
    </div>
  </div>
{/if}
