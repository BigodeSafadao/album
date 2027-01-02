<script>
  // Ferramentas → Privacidade. A IA separa o que parece íntimo e, com a senha criada, guarda sozinha na Pasta trancada.
  // Aqui você consulta por grupos (pessoas e estilos) e corrige. As respostas ensinam a IA.
  import { onDestroy } from "svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura, patch, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { criarLista } from "../lib/lista.js";
  import { numero } from "../lib/util.js";

  const PAGINA = 60;
  let s = $state(null), vista = $state("conferir"), grupo = $state(null), grupos = $state([]), fotos = $state([]);
  let mostrar = $state(false), espiando = $state(null), ocupado = $state(false), carregou = $state(false), pedido = 0;
  let senha = $state(""), erro = $state(""), fim = $state(null);

  const VISTAS = [["conferir", "A IA desconfia"], ["intimas", "Confirmadas"], ["pasta", "Na dúvida"], ["nao", "Não são"]];
  const TEXTO = {
    conferir: "A nota é o quanto a IA acha que é íntima. Se ela errou, diga que não é: a foto volta, e a IA aprende com as parecidas.",
    intimas: "Você confirmou que são íntimas.",
    nao: "Você disse que não são. Aparecem normalmente.",
    pasta: "A IA ficou em dúvida, ou quase tudo na mesma pasta é íntimo. Ficam fora do Início, das histórias e de Descobrir, mas continuam em Fotos.",
  };
  const ICONES = { manga: "albuns", desenho: "editar", video: "play", print: "texto", foto: "fotos" };
  const fechada = $derived(!!s && s.tem_senha && !s.aberta);
  const filtro = $derived(`vista=${vista}${grupo ? "&grupo=" + encodeURIComponent(grupo) : ""}`);
  const escolhido = $derived(grupos.find((g) => g.id === grupo));
  const total = $derived(!s ? 0 : escolhido ? escolhido.n : s[vista]);

  async function carregar() {
    const meu = ++pedido;
    try {
      const r = await api("/api/privacidade");
      const [g, f] = r.situacao !== "pronta" || (r.tem_senha && !r.aberta) ? [[], { fotos: [] }]
        : await Promise.all([api(`/api/privacidade/grupos?vista=${vista}`), api(`/api/privacidade/fotos?${filtro}&n=${PAGINA}`)]);
      if (meu !== pedido) return;
      s = r; grupos = g; fotos = f.fotos; carregou = true;
      if (grupo && !g.some((x) => x.id === grupo)) grupo = null;
    } catch (e) { avisar(e.message); }
  }
  async function mais() {
    if (ocupado || fotos.length >= total || !fotos.length) return;
    ocupado = true;
    const meu = pedido;
    try {
      const f = await api(`/api/privacidade/fotos?${filtro}&n=${PAGINA}&inicio=${fotos.length}`);
      if (meu === pedido) { const ja = new Set(fotos.map((x) => x.id)); fotos = [...fotos, ...f.fotos.filter((x) => !ja.has(x.id))]; }
    } catch (e) { avisar(e.message); }
    ocupado = false;
  }
  $effect(() => { app.versaoDados; filtro; carregar(); });
  $effect(() => {
    if (!fim) return;
    const olho = new IntersectionObserver((e) => e[0].isIntersecting && mais(), { rootMargin: "600px" });
    olho.observe(fim);
    return () => olho.disconnect();
  });
  const trocar = (v, g = null) => { if (v !== vista) grupos = []; vista = v; grupo = g; fotos = []; carregou = false; espiando = null; };

  // A mesma sessão da Pasta trancada: saiu da tela, tranca.
  onDestroy(() => { if (s?.aberta) post("/api/trancada/fechar").catch(() => {}); });
  async function abrir(e) {
    e.preventDefault(); erro = "";
    try { await post("/api/trancada/abrir", { senha }); senha = ""; await carregar(); } catch (x) { erro = x.message; }
  }

  async function responder(corpo, n, sim) {
    if (ocupado) return;
    ocupado = true;
    try {
      const r = await post("/api/privacidade/responder", { ...corpo, sim });
      const foi = new Set(r.ids);
      fotos = fotos.filter((f) => !foi.has(f.id));
      avisar(`${r.ids.length === 1 ? "Marcada" : `${numero(r.ids.length)} marcadas`} como ${sim ? "íntima" : "não íntima"}${r.ids.length === 1 ? "" : "s"}`, {
        ms: 8000, rotulo: "Desfazer", acao: async () => { await post("/api/privacidade/responder", { ids: r.ids, sim: null }); carregar(); } });
      if (corpo.vista || fotos.length < 12) await carregar();
      else { s = await api("/api/privacidade"); grupos = await api(`/api/privacidade/grupos?vista=${vista}`); }
    } catch (e) { avisar(e.message); }
    ocupado = false;
  }
  const uma = (f, sim) => responder({ ids: [f.id] }, 1, sim);
  function todas(sim) {
    const nome = escolhido ? `“${escolhido.nome}”` : "esta lista inteira";
    app.dialogo = {
      tipo: "confirmar", titulo: `${numero(total)} ${total === 1 ? "item" : "itens"}: ${sim ? "são íntimos" : "não são íntimos"}?`,
      texto: `Vale para ${nome}, inclusive o que ainda não apareceu na tela.\n\n${sim ? "Continuam guardados." : "Saem da Pasta trancada e voltam para Fotos."} Nenhum arquivo muda de lugar no HD.`,
      botao: sim ? "São íntimos" : "Não são", aoConfirmar: () => responder({ vista, grupo }, total, sim),
    };
  }

  async function mudar(corpo, texto) {
    try { s = { ...s, ...(await patch("/api/privacidade", corpo)) }; if (texto) avisar(texto); setTimeout(dadosMudaram, 5000); } catch (e) { avisar(e.message); }
  }
  function devolver() {
    app.dialogo = { tipo: "confirmar", titulo: "Devolver tudo que a IA guardou?", botao: "Devolver",
      texto: "Tudo o que a IA pôs sozinha na Pasta trancada volta para Fotos, e ela para de guardar sozinha. O que você trancou com a mão continua lá.",
      aoConfirmar: async () => { await mudar({ devolver: true }, "Devolvido para Fotos"); carregar(); } };
  }
  function clicar(f, i) {
    if (mostrar) app.visor = { grade: Object.assign(criarLista(fotos.map((x) => [x.id, null, 0, 0, x.video ? 1 : 0, null, null, 0])), { sequencia: false }), chave: "lista", i };
    else espiando = espiando === f.id ? null : f.id;
  }
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:8px">
    <button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button>
    <h1 style="margin:0">Privacidade</h1>
  </div>

  {#if s}
    {#if s.situacao === "sem_ia"}
      <p class="aviso-priv">Para isso funcionar, a <a href="#/ia">inteligência artificial</a> precisa estar ligada.</p>
    {:else if s.situacao === "preparando"}
      <p class="aviso-priv">A IA está dando as primeiras notas. Volte daqui a um minuto.</p>
    {:else if s.situacao === "desligada"}
      <p class="aviso-priv">A separação está desligada: fotos íntimas podem aparecer no Início e nas histórias.<span style="flex:1"></span><button class="btn" onclick={() => mudar({ ligada: true })}>Ligar</button></p>
    {:else}
      <section class="estado-priv" class:ativo={s.tem_senha && s.sozinha}>
        <span class="cadeado"><Icone nome={s.tem_senha && s.sozinha ? "cadeado" : "cadeadoAberto"} tamanho={30} /></span>
        <div class="txt">
          {#if !s.tem_senha}
            <b>Falta criar a senha</b>
            <span>Hoje a IA só identifica: {numero(s.conferir + s.intimas)} itens suspeitos continuam em Fotos. Com a senha criada, ela guarda tudo sozinha na Pasta trancada. Nenhum arquivo muda de lugar no HD.</span>
          {:else if s.sozinha}
            <b>A IA guarda sozinha</b>
            <span>{numero(s.guardadas)} {s.guardadas === 1 ? "item guardado" : "itens guardados"}. Só aparecem aqui e na <a href="#/trancada">Pasta trancada</a>, com a senha. Se ela errar, diga que não é e a foto volta.</span>
          {:else}
            <b>A IA só identifica</b>
            <span>{numero(s.guardadas)} {s.guardadas === 1 ? "item está" : "itens estão"} na Pasta trancada. Os novos suspeitos continuam em Fotos até você guardar.</span>
          {/if}
        </div>
        {#if !s.tem_senha}<button class="btn" onclick={() => ir("trancada")}>Criar a senha</button>
        {:else}
          <div class="lado">
            <button class="btn {s.sozinha ? "sec" : ""}" onclick={() => mudar({ sozinha: !s.sozinha }, s.sozinha ? "A IA não guarda mais sozinha" : "A IA volta a guardar sozinha")}>{s.sozinha ? "Parar de guardar" : "Guardar sozinha"}</button>
            {#if s.aberta && s.guardadas}<button class="link-sutil" onclick={devolver}>Devolver tudo</button>{/if}
          </div>
        {/if}
      </section>

      {#if s.videos.total && s.videos.feitos + s.videos.erros < s.videos.total}
        <p class="meta nota-videos"><Icone nome="info" tamanho={18} />A IA está olhando os vídeos por inteiro: {numero(s.videos.feitos)} de {numero(s.videos.total)}. Até terminar, vídeo ainda não olhado fica fora do Início.</p>
      {/if}

      {#if fechada}
        <form class="senha-priv" onsubmit={abrir}>
          <b>Digite a senha para ver</b>
          <!-- svelte-ignore a11y_autofocus -->
          <input class="campo" type="password" placeholder="Senha da Pasta trancada" bind:value={senha} autocomplete="current-password" autofocus />
          {#if erro}<div class="erro">{erro}</div>{/if}
          <button class="btn" disabled={!senha}>Abrir</button>
          <a class="meta" href="#/trancada">Esqueci a senha</a>
        </form>
      {:else}
        <div class="abas" style="padding:18px 0 6px">
          {#each VISTAS as [id, nome] (id)}<button class:ativa={vista === id} onclick={() => trocar(id)}>{nome} ({numero(s[id])})</button>{/each}
        </div>
        <p class="meta" style="max-width:74ch">{TEXTO[vista]}</p>

        {#if grupos.length > 1 || grupo}
          <div class="grupos" role="group" aria-label="Grupos">
            <button class:ativo={!grupo} onclick={() => trocar(vista)}><span class="bola"><Icone nome="fotos" tamanho={22} /></span><b>Tudo</b><small>{numero(s[vista])}</small></button>
            {#each grupos as g (g.id)}
              <button class:ativo={grupo === g.id} onclick={() => trocar(vista, g.id)}>
                <span class="bola">{#if g.rosto}<img src="/api/rostos/{g.rosto}/imagem" alt="" loading="lazy" />{:else}<Icone nome={ICONES[g.id] || "fotos"} tamanho={22} />{/if}</span>
                <b>{g.nome}</b><small>{numero(g.n)}</small></button>
            {/each}
          </div>
        {/if}

        {#if fotos.length}
          <div class="barra-priv">
            <button class="btn sec" onclick={() => (mostrar = !mostrar)}><Icone nome="olho" tamanho={18} />{mostrar ? "Embaçar" : "Mostrar as imagens"}</button>
            <span style="flex:1"></span>
            {#if vista !== "nao"}<button class="btn sec" disabled={ocupado} onclick={() => todas(false)}>{total === 1 ? "Este não é" : `Nenhum dos ${numero(total)} é`}</button>{/if}
            {#if vista === "conferir" || vista === "pasta"}<button class="btn" disabled={ocupado} onclick={() => todas(true)}>{total === 1 ? "Este é" : `Todos os ${numero(total)} são`}</button>{/if}
          </div>
          <div class="grade-priv">
            {#each fotos as f, i (f.id)}
              <div class="item-priv" class:aberta={mostrar || espiando === f.id}>
                <button class="img-priv" title={mostrar ? "Abrir" : "Clique para ver"} onclick={() => clicar(f, i)} aria-label={mostrar ? "Abrir" : "Ver ou embaçar"}><img src={miniatura(f.id)} alt="" loading="lazy" draggable="false" />
                  {#if f.video}<span class="marca-video"><Icone nome="play" tamanho={18} /></span>{/if}{#if vista === "conferir"}<span class="nota">{f.nota}%</span>{/if}</button>
                <div class="resp">
                  {#if vista !== "nao"}<button disabled={ocupado} onclick={() => uma(f, false)}>Não é</button>{/if}
                  {#if vista !== "intimas"}<button class="sim" disabled={ocupado} onclick={() => uma(f, true)}>É íntima</button>{/if}
                </div>
              </div>
            {/each}
          </div>
          <div bind:this={fim} style="height:1px"></div>
          {#if total > fotos.length}<p class="meta" style="text-align:center">Mostrando {numero(fotos.length)} de {numero(total)}</p>{/if}
        {:else if carregou}<p class="meta" style="padding:30px 0">Nada aqui agora.</p>{/if}
      {/if}
      <p class="meta" style="margin-top:28px"><button class="link-sutil" onclick={() => mudar({ ligada: false })}>Desligar a separação de fotos íntimas</button></p>
    {/if}
  {/if}
</div>

<style>
  .aviso-priv { display: flex; gap: 10px; align-items: center; background: var(--painel); border: 1px solid var(--borda); border-radius: 14px; padding: 14px 18px; max-width: 760px; margin: 16px 0 0; line-height: 1.45; }
  .estado-priv { display: flex; align-items: center; gap: 20px; flex-wrap: wrap; max-width: 920px; margin-top: 18px; padding: 20px 24px; border-radius: 20px; background: var(--painel); border: 1px solid var(--borda); }
  .estado-priv .txt { flex: 1; min-width: 260px; display: flex; flex-direction: column; gap: 4px; line-height: 1.5; }
  .estado-priv b { font-size: 18px; font-weight: 500; } .estado-priv .txt span { color: var(--suave); font-size: 14px; }
  .cadeado { width: 60px; height: 60px; border-radius: 50%; display: grid; place-items: center; background: var(--painel2); color: var(--suave); flex: none; }
  .ativo .cadeado { background: var(--destaque-fundo); color: var(--destaque); }
  .lado { display: flex; flex-direction: column; align-items: center; gap: 8px; }
  .nota-videos { display: flex; gap: 8px; align-items: center; margin: 14px 0 0; max-width: 920px; } .nota-videos :global(.ic-svg) { flex: none; }
  .senha-priv { display: flex; flex-direction: column; gap: 12px; width: 320px; max-width: 100%; margin: 48px auto; text-align: center; } .senha-priv .btn { justify-content: center; } .senha-priv b { font-size: 18px; font-weight: 500; }
  .grupos { display: flex; gap: 6px; overflow-x: auto; padding: 10px 0 8px; }
  .grupos button { flex: none; width: 104px; border: 0; background: none; color: var(--texto); font: inherit; cursor: pointer; padding: 10px 4px; border-radius: 16px; display: flex; flex-direction: column; align-items: center; gap: 2px; }
  .grupos button:hover { background: var(--hover); }
  .bola { width: 62px; height: 62px; border-radius: 50%; overflow: hidden; display: grid; place-items: center; background: var(--painel2); color: var(--suave); margin-bottom: 6px; box-shadow: 0 0 0 2px var(--fundo), 0 0 0 4px transparent; transition: box-shadow .2s; }
  .bola img { width: 100%; height: 100%; object-fit: cover; }
  .grupos .ativo .bola { box-shadow: 0 0 0 2px var(--fundo), 0 0 0 4px var(--destaque); }
  .grupos b { font-size: 13px; font-weight: 500; line-height: 1.25; text-align: center; } .grupos small { color: var(--suave); font-variant-numeric: tabular-nums; }
  .barra-priv { display: flex; gap: 10px; flex-wrap: wrap; margin: 12px 0 16px; }
  .barra-priv .btn { display: inline-flex; gap: 8px; align-items: center; }
  .grade-priv { display: grid; grid-template-columns: repeat(auto-fill, minmax(168px, 1fr)); gap: 14px; }
  .item-priv { border-radius: 16px; overflow: hidden; background: var(--painel); border: 1px solid var(--borda); }
  .img-priv { position: relative; display: block; width: 100%; aspect-ratio: 1; border: 0; padding: 0; overflow: hidden; cursor: pointer; background: var(--placeholder); }
  .img-priv img { width: 100%; height: 100%; object-fit: cover; filter: blur(22px); transform: scale(1.15); transition: filter .3s, transform .3s; display: block; }
  .aberta .img-priv img { filter: none; transform: none; }
  .nota, .marca-video { position: absolute; top: 8px; background: rgba(0,0,0,.65); color: #fff; border-radius: 10px; padding: 3px 9px; font-size: 13px; font-variant-numeric: tabular-nums; } .nota { right: 8px; } .marca-video { left: 8px; padding: 3px 5px; display: grid; }
  .resp { display: flex; } .resp button { flex: 1; border: 0; background: transparent; color: var(--suave); font: inherit; font-size: 14px; padding: 11px 4px; cursor: pointer; transition: background .15s, color .15s; }
  .resp button:hover { background: var(--hover); color: var(--texto); } .resp .sim { color: var(--destaque); } .resp button + .sim { border-left: 1px solid var(--borda); }
</style>
