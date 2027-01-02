<script>
  // Pasta trancada: fotos que só aparecem com a senha. O arquivo continua no mesmo lugar do HD.
  import { onDestroy, onMount, untrack } from "svelte";
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import PastasTrancadas from "../componentes/PastasTrancadas.svelte";
  import { api, patch, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, excluirParaSempre, ir } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let st = $state(null);          // { tem_senha, aberta, itens }
  let modo = $state("abrir");     // abrir | criar | recuperar | codigo | trocar
  let senha = $state(""), senha2 = $state(""), codigo = $state(""), nova = $state("");
  let codigoNovo = $state("");
  let erro = $state("");
  let ocupado = $state(false);
  let vigia;

  // As listas abertas. O endereço só leva um número: nem a busca nem o nome da pasta ficam no histórico.
  let listas = $state([]), tipo = $state(null), q = $state(""), info = $state(null), nome = $state(""), refinos = $state(0), diasLixeira = $state(0);
  const aberta = $derived(!!st && st.aberta);
  const base = $derived(app.rota.id !== null && listas[+app.rota.id] !== undefined ? listas[+app.rota.id] : null);
  const vista = $derived(base === null ? null : base.split(":")[1] || "");
  const fonte = $derived(base === null ? null : vista === "lixeira" || !tipo ? base : base.replace(/^trancada/, "trancada." + tipo));
  const ordem = $derived(vista === "conferir" || vista === "busca" || vista === "minha" ? "relevancia" : vista === "lixeira" ? "saida" : "");
  function abrirLista(f) {
    f = f.replace(/^trancada\.(foto|video)/, "trancada");
    listas = [...listas, f]; ir("trancada/" + (listas.length - 1));
  }
  const voltar = () => { q = ""; ir("trancada"); };
  $effect(() => { app.trancada = base === null ? null : { vista, id: vista === "minha" ? +base.split(":")[2] : null }; });

  let pedido = 0;
  async function verInfo(f) {
    const meu = ++pedido;
    if (info && info.fonte !== f) info = null;
    try {
      const r = await api("/api/trancada/lista?fonte=" + encodeURIComponent(f));
      if (meu !== pedido) return;
      if (info && info.refinando && !r.refinando && info.fonte === f) refinos++;      // a IA grande respondeu: lista melhor
      info = { ...r, fonte: f, id: r.vista === "minha" ? +f.split(":")[2] : null };
      if (document.activeElement?.className !== "titulo-editavel") nome = r.sem_nome ? "" : r.nome;
      if (r.refinando) setTimeout(() => { if (meu === pedido && fonte === f) verInfo(f); }, 1500);
    } catch (e) { if (meu === pedido) { avisar(e.message); if (f !== "trancada") voltar(); } }
  }
  $effect(() => {
    app.versaoDados;
    if (fonte === null || !aberta) { pedido++; info = null; return; }
    const f = fonte; untrack(() => verInfo(f));
    if (vista === "lixeira") api("/api/lixeira/info").then((r) => (diasLixeira = r.dias)).catch(() => {});
  });
  async function salvarNome(juntar = false) {
    const novo = nome.trim(), id = base.split(":")[2], volta = () => { nome = info && !info.sem_nome ? info.nome : ""; };
    if (!novo || novo === info.nome) return;
    try {
      const r = await patch("/api/pessoas/" + id, { nome: novo, juntar_se_existir: juntar });
      if (r.juntou_em) { avisar(`Juntado com ${novo}`); abrirLista("trancada:pessoa:" + r.juntou_em); }
      dadosMudaram();
    } catch (e) {
      if (e.status === 409 && e.dados) app.dialogo = { tipo: "confirmar", titulo: `Já existe ${e.dados.nome}`, botao: "Juntar",
        texto: `As duas são a mesma pessoa? Juntando, fica tudo em ${e.dados.nome}.`, aoConfirmar: () => salvarNome(true), aoCancelar: volta };
      else { avisar(e.message); volta(); }
    }
  }
  function apagarPasta() {
    const { id, nome: n } = info;
    app.dialogo = { tipo: "confirmar", titulo: `Apagar a pasta ${n}?`, botao: "Apagar pasta", texto: "Some só a pasta. Os itens continuam na Pasta trancada.",
      aoConfirmar: async () => { await api("/api/trancada/pastas/" + id, { method: "DELETE" }); voltar(); dadosMudaram(); } };
  }

  async function carregar() {
    try {
      st = await api("/api/trancada/estado");
      if (!st.tem_senha && modo !== "codigo") modo = "criar";
    } catch (e) { avisar(e.message); }
  }
  let mexeu = Date.now();
  const mexendo = () => { mexeu = Date.now(); };
  const usando = () => Date.now() - mexeu < 35000 || [...document.querySelectorAll("video")].some((v) => !v.paused);      // assistindo também é usar
  onMount(() => {
    carregar();
    // Passou 10 min sem usar: o app tranca sozinho. A tela acompanha.
    vigia = setInterval(async () => { if (st && st.aberta) { const e = await api("/api/trancada/estado" + (usando() ? "?usando=1" : "")).catch(() => null); if (e && !e.aberta) { app.visor = null; app.dialogo = null; listas = []; tipo = null; st = e; modo = "abrir"; ir("trancada"); } } }, 30000);
  });
  // Saiu da tela: tranca na hora.
  onDestroy(() => { clearInterval(vigia); app.trancada = null; post("/api/trancada/fechar").catch(() => {}); });
  $effect(() => { app.versaoDados; untrack(() => { if (st && st.aberta) carregar(); }); });      // (sem isto, cada resposta pediria outra)

  async function enviar(fazer) {
    erro = ""; ocupado = true;
    try { await fazer(); } catch (e) { erro = e.message; } finally { ocupado = false; }
  }
  const abrir = () => enviar(async () => { await post("/api/trancada/abrir", { senha }); senha = ""; await carregar(); });
  const criar = () => enviar(async () => {
    if (senha !== senha2) throw new Error("As duas senhas não são iguais.");
    const r = await post("/api/trancada/criar", { senha });
    codigoNovo = r.codigo; senha = senha2 = ""; modo = "codigo";
  });
  const recuperar = () => enviar(async () => {
    const r = await post("/api/trancada/recuperar", { codigo, nova });
    codigoNovo = r.codigo; codigo = nova = ""; modo = "codigo";
  });
  const trocar = () => enviar(async () => {
    if (nova !== senha2) throw new Error("As duas senhas novas não são iguais.");
    await post("/api/trancada/trocar", { senha, nova });
    senha = nova = senha2 = ""; modo = "abrir"; avisar("Senha trocada");
  });
  const novoCodigo = () => enviar(async () => {
    const r = await post("/api/trancada/codigo", { senha });
    codigoNovo = r.codigo; senha = nova = senha2 = ""; modo = "codigo";
  });
  async function trancar() { listas = []; q = ""; tipo = null; ir("trancada"); await post("/api/trancada/fechar"); modo = "abrir"; await carregar(); }
  function copiarCodigo() { navigator.clipboard && navigator.clipboard.writeText(codigoNovo).then(() => avisar("Código copiado")); }
</script>

<svelte:window onpointermove={mexendo} onkeydown={mexendo} onwheel={mexendo} />

{#if st && st.aberta && modo !== "codigo" && modo !== "trocar"}
  <div class="cab-pagina cab-trancada">
    {#if fonte === null}
      <Icone nome="cadeadoAberto" />
      <h1>Pasta trancada</h1>
      <span class="sub">{numero(st.itens || 0)} {st.itens === 1 ? "item" : "itens"}</span>
    {:else}
      <button class="icone" title="Voltar para as pastas" onclick={voltar}><Icone nome="voltar" /></button>
      {#if info && info.vista === "pessoa"}
        <input class="titulo-editavel" bind:value={nome} placeholder="Quem é?" maxlength="60" title="Clique para dar ou mudar o nome" onblur={() => salvarNome()}
               onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") { nome = info.sem_nome ? "" : info.nome; e.currentTarget.blur(); } }} />
      {:else}<h1>{info ? info.nome : ""}</h1>{/if}
      {#if info && info.refinando}<span class="giro pequeno" title="A IA está conferindo melhor: a lista ainda vai melhorar"></span>{/if}
      {#if info}<span class="sub">{numero(info.n)} {info.n === 1 ? "item" : "itens"}{info.onde ? ` · ${info.onde}` : info.frase && info.frase !== info.nome ? ` · a IA procura “${info.frase}”` : ""}{vista === "lixeira" && diasLixeira ? ` · depois de ${diasLixeira} dias vão para a Lixeira do Windows` : ""}</span>{/if}
    {/if}
    <span class="espaco"></span>
    {#if vista === "lixeira"}
      <button class="btn perigo com-icone" disabled={!info || !info.n} onclick={() => excluirParaSempre([], null, true)}><Icone nome="excluirSempre" tamanho={20} />Esvaziar</button>
    {:else}
      {#if vista === "minha" && info}
        <button class="icone" title="Mudar o nome ou o que a IA procura" onclick={() => (app.dialogo = { tipo: "pasta-trancada", pasta: { id: info.id, nome: info.nome, frase: info.frase } })}><Icone nome="editar" /></button>
        <button class="icone" title="Apagar só a pasta (os itens ficam)" onclick={apagarPasta}><Icone nome="excluirSempre" /></button>
      {:else if vista === "busca" && info && info.n}
        <button class="btn sec com-icone" onclick={() => (app.dialogo = { tipo: "pasta-trancada", frase: info.nome, aoCriar: (p) => abrirLista(p.fonte) })}><Icone nome="albumMais" tamanho={20} />Virar pasta</button>
      {/if}
      <form class="busca-trancada" onsubmit={(e) => { e.preventDefault(); if (q.trim()) abrirLista("trancada:busca:" + q.trim()); }}>
        <Icone nome="busca" tamanho={18} /><input placeholder="Buscar só aqui dentro" bind:value={q} autocomplete="off" onfocus={() => post("/api/busca/preparar").catch(() => {})} />
      </form>
      <div class="tipos-trancada" role="group" aria-label="Mostrar">
        {#each [[null, "Tudo"], ["foto", "Fotos"], ["video", "Vídeos"]] as [t, rotulo]}<button class:ativo={tipo === t} aria-pressed={tipo === t} onclick={() => (tipo = t)}>{rotulo}</button>{/each}
      </div>
    {/if}
    {#if fonte === null}
      <button class="icone" title="Lixeira da Pasta trancada" onclick={() => abrirLista("trancada:lixeira")}><Icone nome="lixeira" /></button>
      <button class="icone" title="Senha e código de recuperação" onclick={() => { modo = "trocar"; erro = ""; }}><Icone nome="ajustes" /></button>
    {/if}
    <button class="btn com-icone" title="Tranca sozinha ao sair desta tela" onclick={trancar}><Icone nome="cadeado" tamanho={18} />Trancar</button>
  </div>
  {#if fonte === null}
    <PastasTrancadas {tipo} aoAbrir={abrirLista} />
  {:else if info || (vista !== "busca" && vista !== "minha")}
    {#key fonte + refinos + ordem}
      <Grade {fonte} {ordem} tituloGrupo={vista === "conferir" ? "A IA guardou sozinha" : ""} rotuloGrupo={vista === "conferir" ? "Primeiro, as que ela tem menos certeza" : ""} topo={64} ativa={!app.escolhendo} vazioTitulo={vista === "lixeira" ? "Nada na lixeira" : vista === "conferir" ? "Tudo conferido" : vista === "" ? "Pasta trancada vazia" : "Nada aqui"}
             vazioTexto={vista === "lixeira" ? "O que você apagar na Pasta trancada fica aqui até o prazo, e só aparece com a senha." : vista === "" ? "Em Fotos, selecione e toque no <b>cadeado</b>. O item some de todo o app e só aparece aqui, com a senha. O arquivo continua no mesmo lugar do HD."
               : vista === "minha" ? "Ponha itens com “Pôr numa pasta”, ou escreva no lápis o que a IA deve procurar." : vista === "busca" ? "Tente outras palavras. Funciona melhor com o que aparece na imagem." : ""} />
    {/key}
  {:else}<div class="espera-trancada"><span class="giro"></span></div>{/if}
{:else if st}
  <div class="tela-pagina centro-trancada" style="position:absolute;inset:0">
    <div class="caixa-trancada">
      <div class="icone-grande"><Icone nome="cadeado" tamanho={40} /></div>
      {#if modo === "codigo"}
        <h1>Guarde este código</h1>
        <p class="sub">Se esquecer a senha, é só com ele que dá para entrar de novo. Anote num papel ou num lugar seguro: ele não aparece outra vez.</p>
        <div class="codigo-rec">{codigoNovo}</div>
        <div class="acoes" style="justify-content:center">
          <button class="btn sec" onclick={copiarCodigo}><Icone nome="copiar" tamanho={18} />Copiar</button>
          <button class="btn" onclick={async () => { codigoNovo = ""; modo = "abrir"; await carregar(); }}>Já anotei</button>
        </div>
      {:else if modo === "criar"}
        <h1>Criar a pasta trancada</h1>
        <p class="sub">Fotos e vídeos que você puser aqui somem de todo o app (Fotos, álbuns, pastas, marcadores) e só aparecem com a senha. O arquivo continua no mesmo lugar do HD.</p>
        <form onsubmit={(e) => { e.preventDefault(); criar(); }}>
          <input class="campo" type="password" placeholder="Senha (pelo menos 4 caracteres)" bind:value={senha} autocomplete="new-password" />
          <input class="campo" type="password" placeholder="Repita a senha" bind:value={senha2} autocomplete="new-password" />
          {#if erro}<div class="erro">{erro}</div>{/if}
          <button class="btn" type="submit" disabled={ocupado || !senha}>Criar senha</button>
        </form>
      {:else if modo === "recuperar"}
        <h1>Esqueci a senha</h1>
        <p class="sub">Digite o código de recuperação que apareceu quando você criou a senha, e escolha uma senha nova.</p>
        <form onsubmit={(e) => { e.preventDefault(); recuperar(); }}>
          <input class="campo" placeholder="Código (ex.: ABCD-EFGH-JKLM)" bind:value={codigo} autocomplete="off" />
          <input class="campo" type="password" placeholder="Senha nova" bind:value={nova} autocomplete="new-password" />
          {#if erro}<div class="erro">{erro}</div>{/if}
          <button class="btn" type="submit" disabled={ocupado || !codigo || !nova}>Trocar a senha</button>
        </form>
        <button class="link" onclick={() => { modo = "abrir"; erro = ""; }}>Voltar</button>
      {:else if modo === "trocar"}
        <h1>Trocar a senha</h1>
        <form onsubmit={(e) => { e.preventDefault(); trocar(); }}>
          <input class="campo" type="password" placeholder="Senha atual" bind:value={senha} autocomplete="current-password" />
          <input class="campo" type="password" placeholder="Senha nova" bind:value={nova} autocomplete="new-password" />
          <input class="campo" type="password" placeholder="Repita a senha nova" bind:value={senha2} autocomplete="new-password" />
          {#if erro}<div class="erro">{erro}</div>{/if}
          <button class="btn" type="submit" disabled={ocupado || !senha || !nova}>Trocar</button>
        </form>
        <p class="sub">Perdeu o código de recuperação? Digite a senha atual e <button class="link" style="display:inline;margin:0;padding:0" disabled={ocupado || !senha} onclick={novoCodigo}>faça um novo</button>. O antigo para de valer.</p>
        <button class="link" onclick={() => { modo = "abrir"; erro = ""; carregar(); }}>Cancelar</button>
      {:else}
        <h1>Pasta trancada</h1>
        <p class="sub">Digite a senha para ver.</p>
        <form onsubmit={(e) => { e.preventDefault(); abrir(); }}>
          <!-- svelte-ignore a11y_autofocus -->
          <input class="campo" type="password" placeholder="Senha" bind:value={senha} autocomplete="current-password" autofocus />
          {#if erro}<div class="erro">{erro}</div>{/if}
          <button class="btn" type="submit" disabled={ocupado || !senha}>Abrir</button>
        </form>
        <button class="link" onclick={() => { modo = "recuperar"; erro = ""; }}>Esqueci a senha</button>
      {/if}
    </div>
  </div>
{/if}

<style>
  .espera-trancada { position: absolute; inset: 64px 0 0; display: grid; place-items: center; }
  .cab-trancada .btn { display: inline-flex; align-items: center; gap: 8px; }
  .busca-trancada { display: flex; align-items: center; gap: 8px; background: var(--painel2); border-radius: 20px; padding: 0 14px; height: 40px; color: var(--suave); width: min(260px, 30vw); }
  .busca-trancada input { flex: 1; min-width: 0; border: 0; background: none; color: var(--texto); font: inherit; font-size: 14px; outline: none; }
  .busca-trancada:focus-within { box-shadow: 0 0 0 2px var(--destaque); }
  .tipos-trancada { display: flex; background: var(--painel2); border-radius: 20px; padding: 3px; }
  .tipos-trancada button { border: 0; background: none; color: var(--suave); font: inherit; font-size: 14px; padding: 7px 14px; border-radius: 17px; cursor: pointer; }
  .tipos-trancada button:hover { color: var(--texto); }
  .tipos-trancada .ativo { background: var(--fundo); color: var(--texto); font-weight: 500; box-shadow: 0 1px 3px rgba(0,0,0,.25); }
</style>
