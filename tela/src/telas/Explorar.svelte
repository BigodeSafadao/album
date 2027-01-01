<script>
  // Explorar: o ponto de partida da busca (Etapa 7). Pessoas e lugares entram aqui nas próximas partes.
  import { onDestroy } from "svelte";
  import FileiraPessoas from "../componentes/FileiraPessoas.svelte";
  import Icone from "../componentes/Icone.svelte";
  import RevisarPares from "../componentes/RevisarPares.svelte";
  import { api, miniatura } from "../lib/api.js";
  import { comPrevia } from "../lib/cache.js";
  import { app, ir } from "../lib/estado.svelte.js";
  import { criarLista } from "../lib/lista.js";
  import { duracao, numero } from "../lib/util.js";

  let colecoes = $state([]), cidades = $state([]);
  let pares = $state(0), conferindo = $state(false);
  let status = $state(null), pessoas = $state([]), itens = $state([]);
  const carregarPessoas = () => comPrevia("/api/pessoas", (r) => (pessoas = r.pessoas.slice(0, 40)), api).catch(() => {});
  $effect(() => {
    app.versaoDados;
    api("/api/ia").then((r) => (status = r)).catch(() => {});
    carregarPessoas();
    api("/api/pessoas/parecidas?n=0").then((r) => (pares = r.total + r.talvez)).catch(() => {});
    comPrevia("/api/colecoes", (r) => (colecoes = r.colecoes), api).catch(() => {});
    comPrevia("/api/lugares", (r) => (cidades = r.cidades.slice(0, 12)), api).catch(() => {});
    api("/api/itens").then((r) => (itens = r.itens)).catch(() => {});
  });

  // Descobrir: fotos e vídeos ao acaso (a mesma mistura enquanto o app estiver aberto; "Misturar" troca).
  let semente = $state(+(sessionStorage.getItem("explorar.semente") || 0) || Math.floor(Math.random() * 1e9));
  let soltas = $state([]), mais = $state(true), buscando = false, fim;
  try { sessionStorage.setItem("explorar.semente", String(semente)); } catch (e) {}
  async function maisFotos() {
    if (buscando || !mais) return;
    buscando = true;
    try {
      const r = await api(`/api/explorar/surpresa?semente=${semente}&inicio=${soltas.length}&n=60`);
      soltas = [...soltas, ...r.itens]; mais = r.mais;
    } catch (e) { mais = false; }
    buscando = false;
  }
  function misturar() {
    semente = Math.floor(Math.random() * 1e9);
    try { sessionStorage.setItem("explorar.semente", String(semente)); } catch (e) {}
    soltas = []; mais = true; maisFotos();
  }
  const abrir = (i) => { app.visor = { grade: Object.assign(criarLista(soltas), { sequencia: false }), chave: "lista", i }; };
  let observador;
  function vigiarFim(el) {
    observador = new IntersectionObserver((v) => { if (v.some((x) => x.isIntersecting)) maisFotos(); }, { rootMargin: "600px" });
    observador.observe(el);
    return { destroy: () => observador.disconnect() };
  }
  onDestroy(() => observador && observador.disconnect());
  const SUGESTOES = [
    ["Praia", "praia"], ["Aniversário", "festa de aniversário com bolo"], ["Cachorro", "cachorro"], ["Gato", "gato"],
    ["Pôr do sol", "pôr do sol"], ["Comida", "prato de comida"], ["Natal", "árvore de natal"], ["Carro", "carro"],
    ["Montanha", "montanha"], ["Neve", "neve"], ["Bebê", "bebê"], ["Selfie", "selfie"], ["Documentos", "documento de papel"],
    ["Capturas de tela", "captura de tela de celular"], ["Flores", "flores"], ["Noite", "cidade à noite"],
  ];
  const pronta = $derived(status && status.ligada && status.modelo.pronto);
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <h1>Explorar</h1>
  <p class="sub">Procure as fotos pelo que aparece nelas — escreva na busca lá em cima, do jeito que você falaria.</p>
  {#if status && !pronta}
    <div class="cartao aviso-ia">
      <Icone nome="ia" tamanho={36} />
      <div>
        <h3>Ligue a inteligência artificial</h3>
        <p class="meta">A busca por texto e as fotos parecidas rodam no seu PC (nenhuma foto sai do computador).
          É preciso baixar os modelos uma vez (~1,4 GB).</p>
        <div class="acoes" style="justify-content:flex-start"><button class="btn" onclick={() => ir("ia")}>Abrir Inteligência artificial</button></div>
      </div>
    </div>
  {:else if status}
    {#if pessoas.length}
      <div style="display:flex;align-items:center;margin-top:12px"><h2 style="margin:0">Pessoas</h2><span style="flex:1"></span>
        {#if pares}<button class="btn" style="margin-right:8px" onclick={() => (conferindo = true)}>São a mesma? {numero(pares)}</button>{/if}
        <a class="btn sec" href="#/pessoas">Ver todas</a></div>
      <FileiraPessoas {pessoas} aoMudar={carregarPessoas} />
    {/if}
    <h2>Seus itens</h2>
    {#if itens.length}
      <div class="grade-itens">
        {#each itens as i (i.id)}
          <a class="cartao-item" href="#/item/{i.id}">
            <span class="capa-item">{#if i.capa}<img src={miniatura(i.capa)} alt="" loading="lazy" />{:else}<Icone nome="ia" tamanho={32} />{/if}</span>
            <b>{i.nome}</b><small>{numero(i.fotos)} {i.fotos === 1 ? "foto" : "fotos"}{i.duvidas ? ` · ${numero(i.duvidas)} para revisar` : ""}{i.talvez ? ` · ${numero(i.talvez)} em dúvida` : ""}</small>
          </a>
        {/each}
      </div>
    {:else}
      <p class="meta">Ensine o app a achar as suas coisas: selecione de 5 a 10 fotos da sua moto, por exemplo, e clique em
        <Icone nome="ia" tamanho={16} /> <b>Ensinar item</b>. Ele procura as outras, e você responde “é” ou “não é”.</p>
    {/if}
    {#if colecoes.length}
      <h2>Coleções da IA <span class="meta">montadas sozinhas, com o que aparece nas fotos</span></h2>
      <div class="grade-itens">
        {#each colecoes as c (c.nome)}
          <a class="cartao-item" href="#/colecao/{encodeURIComponent(c.nome)}">
            <span class="capa-item"><img src={miniatura(c.capa)} alt="" loading="lazy" /></span>
            <b>{c.nome}</b><small>{c.fotos >= 300 ? "300 ou mais" : numero(c.fotos)} fotos</small>
          </a>
        {/each}
      </div>
    {/if}
    {#if cidades.length}
      <div style="display:flex;align-items:center"><h2>Lugares</h2><span style="flex:1"></span><a class="btn sec" href="#/mapa">Ver no mapa</a></div>
      <div class="grade-itens">
        {#each cidades as c (c.fonte)}
          <a class="cartao-item" href="#/lugar/{encodeURIComponent(c.fonte)}">
            <span class="capa-item"><img src={miniatura(c.capa)} alt="" loading="lazy" /></span>
            <b>{c.nome}</b><small>{numero(c.fotos)} {c.fotos === 1 ? "item" : "itens"}</small>
          </a>
        {/each}
      </div>
    {/if}
    <h2>Procurar</h2>
    {#if status.fotos.feitas + status.fotos.erros < status.fotos.total}
      <p class="meta">A IA está lendo as suas fotos: {numero(status.fotos.feitas)} de {numero(status.fotos.total)}. A busca já funciona com as que ela leu.</p>
    {/if}
    <div class="chips-explorar">
      {#each SUGESTOES as [rotulo, texto]}
        <button class="chip-explorar" onclick={() => ir("busca/" + encodeURIComponent(texto))}><Icone nome="busca" tamanho={18} />{rotulo}</button>
      {/each}
    </div>
    <p class="meta" style="margin-top:18px">Dicas: dá para juntar coisas ("criança na piscina", "bolo de chocolate", "foto em grupo na praia").
      Na foto aberta, o botão <Icone nome="parecidas" tamanho={16} /> mostra as fotos parecidas com ela.</p>
    {#if status.textos && status.textos.com_texto}
      <button class="chip-explorar chip-textos" onclick={() => ir("textos")}><Icone nome="texto" tamanho={18} />Prints e documentos
        <span class="meta">· {numero(status.textos.com_texto)}</span></button>
    {:else if status.texto_ligado && status.modelo_texto && !status.modelo_texto.pronto}
      <p class="meta">Para achar <b>texto escrito nas fotos</b> (prints, documentos), baixe o modelo de texto em <a href="#/ia">Inteligência artificial</a>.</p>
    {/if}
  {/if}
  <div class="cab-descobrir">
    <h2 style="margin:0">Descobrir</h2>
    <span class="meta">fotos e vídeos ao acaso · clique para abrir</span>
    <span style="flex:1"></span>
    <button class="btn sec" onclick={misturar}><Icone nome="aleatorio" tamanho={18} />Misturar</button>
  </div>
  <div class="grade-descobrir">
    {#each soltas as it, i (it[0])}
      <button class="foto-descobrir" style="background-color:{it[6] || 'var(--placeholder)'}" onclick={() => abrir(i)} aria-label="Abrir foto">
        <img src={miniatura(it[0])} alt="" loading="lazy" draggable="false" />
        {#if it[4]}<span class="selo-descobrir">{it[5] ? duracao(it[5]) : ""} <Icone nome="play" tamanho={14} /></span>{/if}
      </button>
    {/each}
  </div>
  {#if mais}<div use:vigiarFim class="fim-descobrir">{soltas.length ? "Carregando mais…" : ""}</div>{/if}
</div>
{#if conferindo}<RevisarPares aoFechar={() => (conferindo = false)} />{/if}
