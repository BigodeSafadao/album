<script>
  // Pasta trancada: fotos que só aparecem com a senha. O arquivo continua no mesmo lugar do HD.
  import { onDestroy, onMount } from "svelte";
  import Grade from "../componentes/Grade.svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, post } from "../lib/api.js";
  import { app, avisar } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let st = $state(null);          // { tem_senha, aberta, itens }
  let modo = $state("abrir");     // abrir | criar | recuperar | codigo | trocar
  let senha = $state(""), senha2 = $state(""), codigo = $state(""), nova = $state("");
  let codigoNovo = $state("");
  let erro = $state("");
  let ocupado = $state(false);
  let vigia;

  async function carregar() {
    try {
      st = await api("/api/trancada/estado");
      if (!st.tem_senha && modo !== "codigo") modo = "criar";
    } catch (e) { avisar(e.message); }
  }
  onMount(() => {
    carregar();
    // Passou 10 min sem usar: o app tranca sozinho. A tela acompanha.
    vigia = setInterval(async () => { if (st && st.aberta) { const e = await api("/api/trancada/estado").catch(() => null); if (e && !e.aberta) { st = e; modo = "abrir"; } } }, 30000);
  });
  // Saiu da tela: tranca na hora.
  onDestroy(() => { clearInterval(vigia); post("/api/trancada/fechar").catch(() => {}); });
  $effect(() => { app.versaoDados; if (st && st.aberta) carregar(); });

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
  async function trancar() { await post("/api/trancada/fechar"); modo = "abrir"; await carregar(); }
  function copiarCodigo() { navigator.clipboard && navigator.clipboard.writeText(codigoNovo).then(() => avisar("Código copiado")); }
</script>

{#if st && st.aberta && modo !== "codigo" && modo !== "trocar"}
  <div class="cab-pagina">
    <Icone nome="cadeadoAberto" />
    <h1>Pasta trancada</h1>
    <span class="sub">{numero(st.itens || 0)} {st.itens === 1 ? "item" : "itens"} · tranca sozinha ao sair desta tela</span>
    <span class="espaco"></span>
    <button class="btn sec" onclick={() => { modo = "trocar"; erro = ""; }}>Trocar senha</button>
    <button class="btn" onclick={trancar}><Icone nome="cadeado" tamanho={18} />Trancar agora</button>
  </div>
  <Grade fonte="trancada" topo={64} ativa={!app.escolhendo} vazioTitulo="Pasta trancada vazia"
         vazioTexto="Em Fotos, selecione e toque no <b>cadeado</b> (ou use o menu ⋮ de uma foto aberta). Elas somem de todo o app e só aparecem aqui, com a senha. O arquivo continua no mesmo lugar do HD." />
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
