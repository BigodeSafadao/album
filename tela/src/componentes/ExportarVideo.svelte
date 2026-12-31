<script>
  // "Criar vídeo": transforma um momento (álbum, período, retrospectiva ou seleção) num MP4 com música.
  import { onDestroy, onMount } from "svelte";
  import { api, miniatura, post } from "../lib/api.js";
  import { app, avisar } from "../lib/estado.svelte.js";
  import { falta, numero, tamanho } from "../lib/util.js";
  import Icone from "./Icone.svelte";

  const d = app.exportarVideo;          // { fonte, ids, chave, titulo, subtitulo }
  let titulo = $state(d.titulo || ""), subtitulo = $state(d.subtitulo || "");
  let qualidade = $state("whatsapp"), segundos = $state(3);
  let musicas = $state([]), musica = $state("__escolhida");
  let plano = $state(null), estado = $state(null), erro = $state("");
  let timer, recalc;
  const nomeBonito = (n) => n.replace(/\.[^.]+$/, "");
  const minSeg = (s) => s >= 60 ? `${Math.floor(s / 60)} min ${String(Math.round(s % 60)).padStart(2, "0")} s` : `${Math.round(s)} s`;
  // Escolher a dedo: quais fotos entram e em que ordem (arrastando).
  let todos = $state([]), maxManual = $state(150);          // [[id, video], ...] de tudo que tem no momento
  let aDedo = $state(false), ordem = $state([]), arrastando = $state(null), escolhendo = $state(false);
  const ehVideo = (id) => { const t = todos.find((x) => x[0] === id); return t && t[1]; };
  const corpo = () => ({ ...(aDedo ? { fonte: null, ids: ordem, ordem_manual: true } : { fonte: d.fonte, ids: d.ids }),
                         chave: d.chave || d.fonte, titulo, subtitulo, qualidade, segundos,
                         musica: musica === "__escolhida" ? null : musica });
  function marcar(id) {
    const i = ordem.indexOf(id);
    if (i >= 0) ordem = ordem.filter((x) => x !== id);
    else if (ordem.length >= maxManual) avisar(`No máximo ${maxManual} fotos e vídeos escolhidos a dedo.`);
    else ordem = [...ordem, id];
    mudou();
  }
  function mover(de, para) {
    if (de === para || de == null || para < 0 || para >= ordem.length) return;
    const nova = [...ordem]; const [x] = nova.splice(de, 1); nova.splice(para, 0, x); ordem = nova; mudou();
  }
  function comecarADedo() {
    if (!aDedo) ordem = plano ? plano.escolhidos.slice(0, maxManual) : [];
    aDedo = true; escolhendo = true; mudou();
  }
  function voltarAutomatico() { aDedo = false; escolhendo = false; ordem = []; mudou(); }

  async function calcular() {
    erro = "";
    try {
      plano = await post("/api/filme/plano", corpo());
      if (!aDedo) { todos = plano.todos || []; maxManual = plano.max_manual || 150; }
    }
    catch (e) { erro = e.message; plano = null; }
  }
  onMount(async () => {
    try { musicas = (await api("/api/musicas")).musicas; } catch { /* sem músicas */ }
    estado = await api("/api/filme/estado").catch(() => null);
    if (estado && estado.rodando) acompanhar();
    else { estado = null; calcular(); }
  });
  onDestroy(() => {
    clearInterval(timer); clearTimeout(recalc);
    // Fechou a janela no meio: o vídeo continua; avisa quando ficar pronto.
    if (estado && estado.rodando) avisarQuandoPronto();
  });
  function mudou() { clearTimeout(recalc); recalc = setTimeout(calcular, 250); }

  async function criar() {
    try { estado = await post("/api/filme", corpo()); acompanhar(); }
    catch (e) { avisar(e.message); }
  }
  function acompanhar() {
    clearInterval(timer);
    timer = setInterval(async () => {
      try {
        estado = await api("/api/filme/estado");
        if (!estado.rodando) clearInterval(timer);
      } catch { clearInterval(timer); }
    }, 500);
  }
  function avisarQuandoPronto() {
    const t = setInterval(async () => {
      const e = await api("/api/filme/estado").catch(() => null);
      if (!e || e.rodando) return;
      clearInterval(t);
      if (e.fase === "pronto") avisar(`Vídeo “${e.titulo}” pronto`, { rotulo: "Mostrar", acao: () => post("/api/filme/mostrar"), ms: 10000 });
      else if (e.fase === "erro") avisar("Não consegui fazer o vídeo: " + e.mensagem, { ms: 10000 });
    }, 1500);
  }
  const cancelar = () => post("/api/filme/cancelar");
  const fechar = () => (app.exportarVideo = null);
  const nomeArquivo = (c) => (c || "").split(/[\\/]/).pop();
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) fechar(); }}>
  <div class="modal janela-video" role="dialog" aria-modal="true">
    <div class="m-cab"><h3><Icone nome="filme" tamanho={20} /> Criar vídeo</h3>
      <div class="caminho">Fotos com zoom lento, vídeos curtos com o próprio som e música — pronto para o WhatsApp</div></div>

    {#if estado && (estado.rodando || estado.fase === "pronto" || estado.fase === "erro" || estado.fase === "cancelado")}
      <div class="m-corpo corpo-video">
        {#if estado.rodando}
          <div><b style="color:var(--texto)">{estado.fase === "preparando" ? "Preparando as fotos…" : "Fazendo o vídeo…"}</b>
            {estado.porcentagem}%{#if estado.restante != null} · falta ~{falta(estado.restante)}{/if}</div>
          <div class="progresso"><div style="width:{estado.porcentagem}%"></div></div>
          <div class="meta">Pode fechar esta janela: o vídeo continua sendo feito e o app avisa quando ficar pronto.</div>
        {:else if estado.fase === "pronto"}
          <!-- svelte-ignore a11y_media_has_caption -->
          <video class="previa-video" src="/api/filme/arquivo?v={estado.fim}" controls autoplay></video>
          <div class="ok-f">Pronto: {nomeArquivo(estado.arquivo)} · {minSeg(estado.duracao)} · {tamanho(estado.bytes)}</div>
          <div class="meta">Salvo em {estado.arquivo.replace(/[\\/][^\\/]+$/, "")}. No WhatsApp: anexar → Galeria/Documento → escolha o arquivo.</div>
        {:else}
          <div class:erro={estado.fase === "erro"}>{estado.mensagem}</div>
        {/if}
      </div>
      <div class="m-rodape">
        {#if estado.rodando}<button class="btn sec" onclick={cancelar}>Cancelar vídeo</button><button class="btn" onclick={fechar}>Fechar</button>
        {:else}
          <button class="btn sec" onclick={() => { estado = null; calcular(); }}>Fazer outro</button>
          {#if estado.fase === "pronto"}
            <a class="btn sec" href="/api/filme/arquivo" download><Icone nome="baixar" tamanho={18} />Baixar</a>
            <button class="btn sec" onclick={() => post("/api/filme/mostrar")}><Icone nome="pasta" tamanho={18} />Mostrar na pasta</button>
          {/if}
          <button class="btn" onclick={fechar}>Fechar</button>
        {/if}
      </div>
    {:else}
      <div class="m-corpo form-video">
        <label>Título <input class="campo" bind:value={titulo} maxlength="80" placeholder="Ex.: Carnaval 2025" /></label>
        <label>Legenda <input class="campo" bind:value={subtitulo} maxlength="120" placeholder="Ex.: 1 a 4 de março" /></label>
        <div class="linha-opcoes">
          <label>Qualidade
            <select class="campo" bind:value={qualidade} onchange={mudou}>
              <option value="whatsapp">WhatsApp (720p, menor)</option><option value="alta">Alta (1080p)</option>
            </select></label>
          <label>Cada foto
            <select class="campo" bind:value={segundos} onchange={mudou}>
              {#each [2, 3, 4, 5] as s}<option value={s}>{s} segundos</option>{/each}
            </select></label>
          <label>Música
            <select class="campo" bind:value={musica} onchange={mudou}>
              <option value="__escolhida">{plano && plano.musica ? `${nomeBonito(plano.musica)} (escolhida)` : plano && plano.musica === "" && musica === "__escolhida" ? "Sem música (escolhido)" : "Aleatória"}</option>
              <option value="">Sem música</option>
              {#each musicas as m}<option value={m}>{nomeBonito(m)}</option>{/each}
            </select></label>
        </div>
        <div class="linha-adedo">
          {#if aDedo}
            <span class="meta"><b style="color:var(--texto)">{numero(ordem.length)}</b> escolhidas a dedo, na sua ordem</span>
            <span class="espaco"></span>
            <button class="btn sec" onclick={() => (escolhendo = !escolhendo)}>{escolhendo ? "Esconder as fotos" : "Mudar as fotos"}</button>
            <button class="btn sec" onclick={voltarAutomatico}>Deixar o app escolher</button>
          {:else}
            <span class="meta">O app escolhe as melhores e põe em ordem de data.</span>
            <span class="espaco"></span>
            <button class="btn sec" disabled={!todos.length} onclick={comecarADedo}><Icone nome="check" tamanho={18} />Escolher as fotos</button>
          {/if}
        </div>
        {#if aDedo && escolhendo}
          <div class="meta">Toque para pôr ou tirar · arraste as escolhidas (embaixo) para mudar a ordem.</div>
          <div class="grade-adedo">
            {#each todos as [id, video] (id)}
              {@const n = ordem.indexOf(id)}
              <button class="mini-adedo" class:marcada={n >= 0} title={n >= 0 ? "Tirar do vídeo" : "Pôr no vídeo"} onclick={() => marcar(id)}>
                <img src={miniatura(id, "p")} alt="" loading="lazy" />
                {#if video}<span class="video-adedo"><Icone nome="play" tamanho={14} /></span>{/if}
                {#if n >= 0}<span class="num-adedo">{n + 1}</span>{/if}
              </button>
            {/each}
          </div>
          {#if ordem.length}
            <div class="meta">Ordem do vídeo:</div>
            <div class="ordem-adedo">
              {#each ordem as id, i (id)}
                <div class="item-ordem" class:arrastando={arrastando === i} draggable="true" role="listitem"
                     ondragstart={(e) => { arrastando = i; e.dataTransfer.effectAllowed = "move"; }}
                     ondragover={(e) => e.preventDefault()}
                     ondrop={(e) => { e.preventDefault(); mover(arrastando, i); arrastando = null; }}
                     ondragend={() => (arrastando = null)}>
                  <img src={miniatura(id, "p")} alt="" draggable="false" />
                  {#if ehVideo(id)}<span class="video-adedo"><Icone nome="play" tamanho={12} /></span>{/if}
                  <span class="num-adedo">{i + 1}</span>
                  <span class="setas-ordem">
                    <button class="icone" title="Mais para o começo" disabled={i === 0} onclick={() => mover(i, i - 1)}><Icone nome="anterior" tamanho={14} /></button>
                    <button class="icone" title="Mais para o fim" disabled={i === ordem.length - 1} onclick={() => mover(i, i + 1)}><Icone nome="proxima" tamanho={14} /></button>
                  </span>
                </div>
              {/each}
            </div>
          {/if}
        {/if}
        {#if erro}<div class="erro">{erro}</div>
        {:else if plano}
          <div class="resumo-video">
            <span><b>{numero(plano.fotos)}</b> fotos</span>{#if plano.videos}<span><b>{numero(plano.videos)}</b> vídeos</span>{/if}
            <span><b>{minSeg(plano.duracao)}</b> de vídeo</span><span>até ~<b>{tamanho(plano.tamanho)}</b></span>
          </div>
          {#if plano.resumido && !aDedo}<div class="meta">São {numero(plano.total)} itens: entram as favoritas e as outras espalhadas pelo tempo ({numero(plano.itens)}), para o vídeo não ficar longo demais.</div>{/if}
          {#if !plano.tem_musicas}<div class="meta">Sem músicas suas na pasta: o vídeo sai só com o som dos vídeos.</div>{/if}
          <div class="meta">Vai para: {plano.pasta}</div>
        {/if}
      </div>
      <div class="m-rodape">
        <button class="btn sec" onclick={fechar}>Cancelar</button>
        <button class="btn" disabled={!plano || !plano.itens || (aDedo && !ordem.length)} onclick={criar}><Icone nome="filme" tamanho={18} />Criar vídeo</button>
      </div>
    {/if}
  </div>
</div>
