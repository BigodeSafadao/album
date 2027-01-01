<script>
  // Importar do celular (iPhone e Android) pelo cabo USB. Só copia o que é novo; nada é apagado do celular.
  import { onDestroy, onMount } from "svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { falta, numero, tamanho } from "../lib/util.js";

  let aparelhos = $state(null), destino = $state(null), pasta = $state(""), escolhido = $state(null);
  let est = $state(null), procurando = $state(false), analise = $state(null);
  let timer, busca;

  async function procurar() {
    procurando = true;
    try {
      const r = await api("/api/celular/aparelhos");
      aparelhos = r.aparelhos; destino = r.destino;
      if (!pasta) pasta = r.destino.pasta;
      if (escolhido && !aparelhos.some((a) => a.caminho === escolhido)) { escolhido = null; analise = null; }
      if (!escolhido && aparelhos.length === 1) escolhido = aparelhos[0].caminho;
      if (!est) { est = r.estado; if (est.rodando) acompanhar(); }
    } catch (e) { avisar(e.message); aparelhos = aparelhos || []; }
    procurando = false;
  }
  onMount(() => {
    procurar();
    // Sem celular: procura de novo de tempos em tempos (é só conectar e desbloquear).
    busca = setInterval(() => { if (aparelhos && !aparelhos.length && !(est && est.rodando)) procurar(); }, 6000);
  });
  onDestroy(() => { clearInterval(timer); clearInterval(busca); });

  const ap = $derived(aparelhos && aparelhos.find((a) => a.caminho === escolhido));

  async function analisar() {
    analise = null;
    try { est = await post("/api/celular/analisar", { caminho: escolhido }); acompanhar(); }
    catch (e) { avisar(e.message); }
  }
  async function importar() {
    try {
      est = await post("/api/celular/importar", { caminho: escolhido, destino: pasta.trim() === destino.pasta ? null : pasta.trim() });
      acompanhar();
    } catch (e) { avisar(e.message); }
  }
  const cancelar = () => post("/api/celular/cancelar").catch(() => {});
  function acompanhar() {
    clearInterval(timer);
    timer = setInterval(async () => {
      try {
        est = await api("/api/celular/estado");
        if (est.rodando) return;
        clearInterval(timer);
        if (est.fase === "analisado") { try { analise = JSON.parse(est.mensagem); } catch { analise = null; } }
        if (est.fase === "pronto") { dadosMudaram(); procurar(); avisar(est.mensagem, { ms: 8000 }); analise = null; }
      } catch { clearInterval(timer); }
    }, 700);
  }
  const ic = (a) => (a.tipo === "iphone" ? "iPhone" : "Android");
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px"><button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button><h1 style="margin:0">Importar do celular</h1></div>
  <p class="sub">Conecte o iPhone ou o Android no PC pelo cabo USB. O app copia só as fotos e vídeos que ainda não vieram,
    confere cada um e organiza por celular, ano e mês. <b>Nada é apagado do celular.</b></p>

  <div class="cartao celular-cartao">
    {#if est && est.rodando}
      {@const p = est.bytes_total ? (est.bytes_feitos / est.bytes_total) * 100 : 0}
      {#if est.fase === "listando"}
        <h3><Icone nome="celular" tamanho={20} />Olhando o que tem no {est.aparelho}…</h3>
        <div class="meta">Num celular com muitas fotos isso leva um ou dois minutos. Deixe o celular desbloqueado.</div>
        <div class="progresso indeterminado"><div style="width:30%"></div></div>
      {:else}
        <h3><Icone nome="celular" tamanho={20} />Copiando do {est.aparelho}…</h3>
        <div class="meta">{numero(est.feitos)} de {numero(est.total)} · {tamanho(est.bytes_feitos)} de {tamanho(est.bytes_total)}
          {#if est.restante != null} · falta ~{falta(est.restante)}{/if}</div>
        <div class="progresso"><div style="width:{p.toFixed(1)}%"></div></div>
        <div class="meta">{numero(est.novos)} novas · {numero(est.ja_tinha)} já estavam no álbum{est.quantos_erros ? ` · ${est.quantos_erros} com problema` : ""}</div>
        <div class="meta atual-backup" title={est.atual}>{est.atual}</div>
        <div class="meta">Deixe o celular conectado e desbloqueado. Se parar, o que já veio fica guardado e dá para continuar depois.</div>
      {/if}
      <div class="acoes"><button class="btn sec" onclick={cancelar}>Parar</button></div>
    {:else}
      <div style="display:flex;align-items:center;gap:8px">
        <h3 style="margin:0"><Icone nome="celular" tamanho={20} />Celulares conectados</h3>
        <span class="espaco"></span>
        <button class="btn sec" disabled={procurando} onclick={procurar}>{procurando ? "Procurando…" : "Procurar de novo"}</button>
      </div>
      {#if aparelhos === null}
        <div class="meta" style="margin-top:10px">Procurando…</div>
      {:else if !aparelhos.length}
        <div class="meta" style="margin-top:10px">Nenhum celular encontrado. Conecte pelo cabo, desbloqueie e siga as dicas abaixo — o app procura sozinho a cada poucos segundos.</div>
      {:else}
        {#each aparelhos as a (a.caminho)}
          <label class="aparelho" class:marcado={escolhido === a.caminho}>
            <input type="radio" name="aparelho" checked={escolhido === a.caminho} onchange={() => { escolhido = a.caminho; analise = null; }} />
            <Icone nome="celular" tamanho={24} />
            <div>
              <div><b>{a.nome}</b> <span class="etiq">{ic(a)}</span></div>
              <div class="meta">{a.armazenamentos.length ? a.armazenamentos.join(", ") : "Sem acesso às fotos: desbloqueie o celular" + (a.tipo === "iphone" ? " e toque em “Confiar”" : " e escolha “Transferência de arquivos”")}
                {#if a.ja_importados} · {numero(a.ja_importados)} já importadas antes{/if}</div>
            </div>
          </label>
        {/each}

        {#if est && est.fase === "erro"}<div class="meta erro" style="margin:8px 0">{est.mensagem}</div>{/if}
        {#if est && est.fase === "cancelado"}<div class="meta" style="margin:8px 0">{est.mensagem}</div>{/if}
        {#if est && est.fase === "pronto" && !analise}
          <div class="ok-f" style="margin:8px 0">{est.mensagem}</div>
          {#if est.erros && est.erros.length}
            <details class="meta"><summary>{est.quantos_erros} arquivo(s) não vieram (tente de novo)</summary>
              {#each est.erros as er}<div>{er.arquivo}: {er.erro}</div>{/each}</details>
          {/if}
          <div class="acoes" style="justify-content:flex-start"><button class="btn sec" onclick={() => ir("fotos")}>Ver nas Fotos</button></div>
        {/if}

        {#if analise}
          <div class="plano-backup">
            {#if analise.arquivos}
              <div><b>{numero(analise.arquivos)} novas para trazer</b> — {numero(analise.fotos)} fotos{analise.videos ? ` e ${numero(analise.videos)} vídeos` : ""} ({tamanho(analise.bytes)})</div>
              <div class="meta">{numero(analise.no_celular)} fotos e vídeos no celular; as outras já vieram antes.
                As que já estiverem no álbum (ex.: pelo backup do iCloud ou do Google) são reconhecidas e não duplicam.</div>
              <label class="meta campo-destino">Guardar em
                <input class="campo" bind:value={pasta} maxlength="300" />
                {#if pasta.trim() !== destino.pasta}<button class="btn sec" onclick={() => (pasta = destino.pasta)}>Padrão</button>{/if}</label>
              <div class="meta">Fica assim: {pasta.replace(/[\\/]+$/, "")}\{ap ? ap.nome : "Celular"}\2025\2025-08\IMG_0001.JPG — e entra no álbum na hora.</div>
              <div class="acoes"><button class="btn" onclick={importar}><Icone nome="baixar" tamanho={18} />Importar {numero(analise.arquivos)} agora</button></div>
            {:else}
              <div class="ok-f">Nada novo: tudo que tem no celular ({numero(analise.no_celular)}) já veio para o app.</div>
            {/if}
          </div>
        {:else if ap && ap.armazenamentos.length}
          <div class="acoes"><button class="btn" onclick={analisar}>Ver o que tem de novo no {ap.nome}</button></div>
        {/if}
      {/if}
    {/if}
  </div>

  <div class="dicas-celular">
    <div class="cartao">
      <h3>iPhone</h3>
      <ol class="meta">
        <li>Conecte o cabo e <b>desbloqueie</b> o iPhone.</li>
        <li>Na pergunta “Confiar neste computador?”, toque em <b>Confiar</b> e digite o código.</li>
        <li>No PC precisa ter o app <b>Dispositivos Apple</b> (ou o iTunes), da Microsoft Store.</li>
        <li>Dica: em Ajustes → Fotos → “Transferir para Mac ou PC”, escolha <b>Manter Originais</b> (vem no formato original, HEIC, sem perder qualidade).</li>
        <li>Fotos só no iCloud (“Otimizar armazenamento”) não estão no iPhone: elas não aparecem pelo cabo.</li>
      </ol>
    </div>
    <div class="cartao">
      <h3>Android</h3>
      <ol class="meta">
        <li>Conecte o cabo e <b>desbloqueie</b> o celular.</li>
        <li>Puxe a barra de notificações, toque em “Carregando via USB” e escolha <b>Transferência de arquivos</b> (ou “MTP”).</li>
        <li>O app traz a Câmera (DCIM), Imagens, Capturas de tela, Filmes e as fotos e vídeos recebidos no WhatsApp.</li>
        <li>Não vêm: o que você enviou no WhatsApp (já está no celular de quem fez), miniaturas e a lixeira do celular.</li>
      </ol>
    </div>
  </div>
  <p class="meta" style="margin-top:12px">Não apareceu? Rode <b>diagnosticar_celular.bat</b> na pasta do app com o celular conectado e mande o arquivo <b>diagnostico-celular.txt</b>.</p>
</div>
