<script>
  import CartaoAprimorar from "../componentes/CartaoAprimorar.svelte";
  // Ferramentas → Inteligência artificial (Etapa 7). Regra 13: começa desligada; o app funciona igual sem ela.
  import { onDestroy } from "svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, patch, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { falta, numero, tamanho } from "../lib/util.js";

  let s = $state(null), pasta = $state(""), timer;
  async function carregar() {
    try {
      s = await api("/api/ia");
      if (!pasta || !s.download.rodando) pasta = s.pasta_modelos;
      const ocupado = s.download.rodando || (s.ligada && ((s.modelo.pronto && s.fotos.feitas + s.fotos.erros < s.fotos.total)
        || (s.rostos_ligado && s.modelo_rostos.pronto && s.rostos.feitas < s.rostos.total)
        || (s.modelo.pronto && s.partes.feitas < s.partes.total)
        || (s.reforco_ligado && s.modelo_reforco.pronto && s.reforco.feitas < s.reforco.total)
        || (s.texto_ligado && s.modelo_texto.pronto && s.textos.feitas < s.textos.total)));
      clearTimeout(timer);
      timer = setTimeout(carregar, ocupado ? 1500 : 8000);
    } catch (e) { avisar(e.message); }
  }
  carregar();
  onDestroy(() => clearTimeout(timer));

  async function mudar(corpo, texto) {
    try { s = await patch("/api/ia", corpo); pasta = s.pasta_modelos; if (texto) avisar(texto); dadosMudaram(); carregar(); }
    catch (e) { avisar(e.message); }
  }
  async function baixar() {
    if (pasta.trim() !== s.pasta_modelos) await mudar({ pasta_modelos: pasta.trim() });
    try { await post("/api/ia/baixar"); carregar(); } catch (e) { avisar(e.message); }
  }
  let diario = $state(null);
  $effect(() => { app.versaoDados; api("/api/ia/acoes").then((r) => (diario = r)).catch(() => {}); });
  async function desfazer(a) {
    try { await post(`/api/ia/acoes/${a.id}/desfazer`); avisar("Separadas de novo. Ela não junta mais essas duas."); dadosMudaram(); } catch (e) { avisar(e.message); }
  }
  const pct = (a, b) => (b ? Math.min(100, (a / b) * 100) : 0);
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:8px">
    <button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button>
    <h1 style="margin:0">Inteligência artificial</h1>
  </div>
  <p class="sub" style="margin-top:8px">Procure as fotos pelo que aparece nelas ("praia", "bolo de aniversário", "cachorro na neve")
    e ache as parecidas com uma foto. <b>Tudo roda no seu PC: nenhuma foto sai do computador.</b></p>

  {#if s}
    <div class="cartao ia-cartao">
      <label class="linha-ia">
        <input type="checkbox" checked={s.ligada} onchange={(e) => mudar({ ligada: e.currentTarget.checked },
          e.currentTarget.checked ? "IA ligada" : "IA desligada: a busca e as parecidas ficam paradas (nada é apagado)")} />
        <div><b>Usar a inteligência artificial</b>
          <div class="meta">Desligada, o app funciona igual — só sem a busca por texto e as fotos parecidas.</div></div>
      </label>

      <label class="linha-ia" style="margin-top:10px">
        <input type="checkbox" checked={s.rostos_ligado} onchange={(e) => mudar({ rostos: e.currentTarget.checked },
          e.currentTarget.checked ? "Reconhecer pessoas: ligado" : "Reconhecer pessoas: desligado (as pessoas já achadas continuam)")} />
        <div><b>Reconhecer pessoas</b>
          <div class="meta">Acha os rostos e junta as fotos de cada pessoa (você dá os nomes em Pessoas).</div></div>
      </label>

      <label class="linha-ia" style="margin-top:10px">
        <input type="checkbox" checked={s.texto_ligado} onchange={(e) => mudar({ texto: e.currentTarget.checked },
          e.currentTarget.checked ? "Ler o texto das fotos: ligado" : "Ler o texto das fotos: desligado (o que já foi lido continua)")} />
        <div><b>Ler o texto dentro das fotos</b>
          <div class="meta">Prints, documentos, boletos, placas: buscar "boleto" ou "CPF" acha a foto, e na foto aberta dá para copiar o texto.</div></div>
      </label>

      <label class="linha-ia" style="margin-top:10px">
        <input type="checkbox" checked={s.reforco_ligado} onchange={(e) => mudar({ reforco: e.currentTarget.checked },
          e.currentTarget.checked ? "IA reforçada: ligada" : "IA reforçada: desligada (o que ela já leu continua guardado)")} />
        <div><b>IA reforçada</b>
          <div class="meta">Um segundo modelo, bem maior, olha as fotos junto com o primeiro: a busca e os itens acertam mais. Usa ~{tamanho(s.modelo_reforco.bytes)} de disco e ~4 GB de memória ao buscar.</div></div>
      </label>

      <label class="linha-ia" style="margin-top:10px">
        <input type="checkbox" checked={s.sozinha} onchange={(e) => mudar({ sozinha: e.currentTarget.checked },
          e.currentTarget.checked ? "A IA age sozinha quando tem certeza" : "A IA só pergunta, não junta ninguém sozinha")} />
        <div><b>Agir sozinha quando tem certeza</b>
          <div class="meta">Junta pessoas repetidas sem perguntar e anota tudo no diário abaixo, com botão para desfazer. Nunca mexe nas fotos.</div></div>
      </label>

      <h3>1. Modelos</h3>
      <div class="meta">Busca: SigLIP 2 (~{tamanho(s.modelo.bytes)}), que entende português.
        {#if s.rostos_ligado}Pessoas: InsightFace buffalo_l (~{tamanho(s.modelo_rostos.bytes)}).{/if}
        {#if s.texto_ligado}Texto: PP-OCRv5 latin (~{tamanho(s.modelo_texto.bytes)}).{/if}
        Os mesmos do Immich. Baixam uma vez do Hugging Face e cada arquivo é conferido.</div>
      <label class="meta campo-destino">Pasta dos modelos
        <input class="campo" bind:value={pasta} maxlength="300" disabled={s.download.rodando} />
        {#if s.pasta_escolhida}<button class="btn sec" disabled={s.download.rodando} onclick={() => mudar({ pasta_modelos: "" })}>Padrão</button>{/if}
        {#if pasta.trim() !== s.pasta_modelos}<button class="btn sec" onclick={() => mudar({ pasta_modelos: pasta.trim() }, "Pasta dos modelos mudou")}>Usar esta</button>{/if}
      </label>
      {#if s.download.rodando}
        {@const d = s.download}
        <div class="meta"><b style="color:var(--texto)">{d.fase === "conferindo" ? "Conferindo…" : "Baixando…"}</b>
          {tamanho(d.bytes_feitos)} de {tamanho(d.bytes_total)}{#if d.restante != null} · falta ~{falta(d.restante)}{/if} · {d.atual}</div>
        <div class="progresso"><div style="width:{pct(d.bytes_feitos, d.bytes_total).toFixed(1)}%"></div></div>
        <div class="acoes" style="justify-content:flex-start"><button class="btn sec" onclick={() => post("/api/ia/cancelar")}>Parar (continua depois)</button></div>
      {:else if !s.faltam_bytes}
        <div class="ok-f">Modelos prontos em {s.pasta_modelos}</div>
      {:else}
        {#if s.download.fase === "erro" || s.download.fase === "cancelado"}<div class="meta" class:erro={s.download.fase === "erro"}>{s.download.mensagem}</div>{/if}
        {#if s.modelo.pronto}<div class="ok-f">Modelo da busca pronto</div>{/if}
        <div class="acoes" style="justify-content:flex-start"><button class="btn" onclick={baixar}><Icone nome="baixar" tamanho={18} />
          {s.modelo.pronto ? "Baixar o que falta" : "Baixar os modelos"} (~{tamanho(s.faltam_bytes)})</button></div>
      {/if}

      <h3>2. Ler as fotos</h3>
      {#if !s.ligada}
        <div class="meta">Ligue a IA (acima) para ela começar.</div>
      {:else if !s.modelo.pronto}
        <div class="meta">Começa assim que o modelo terminar de baixar.</div>
      {:else}
        {@const f = s.fotos}
        <div class="meta">{numero(f.feitas)} de {numero(f.total)} fotos e vídeos lidos{f.erros ? ` · ${numero(f.erros)} não deram para ler` : ""}
          {#if f.feitas + f.erros < f.total} — continua em segundo plano (espera se você estiver jogando em tela cheia){/if}</div>
        <div class="progresso"><div style="width:{pct(f.feitas + f.erros, f.total).toFixed(1)}%"></div></div>
        {#if s.rostos_ligado && s.modelo_rostos.pronto}
          {@const r = s.rostos}
          <div class="meta" style="margin-top:10px">Pessoas: {numero(r.feitas)} de {numero(r.total)} fotos olhadas · {numero(r.rostos)} rostos · {numero(r.pessoas)} pessoas</div>
          <div class="progresso"><div style="width:{pct(r.feitas, r.total).toFixed(1)}%"></div></div>
        {/if}
        <div class="meta" style="margin-top:10px">Detalhes: {numero(s.partes.feitas)} de {numero(s.partes.total)} fotos olhadas por partes (acha objetos pequenos)</div>
        <div class="progresso"><div style="width:{pct(s.partes.feitas, s.partes.total).toFixed(1)}%"></div></div>
        {#if s.rostos_ligado && s.modelo_rostos.pronto}
          <div class="meta" style="margin-top:10px">Rostos de perto: {numero(s.de_perto.feitas)} de {numero(s.de_perto.total)} fotos (os pequenos ou meio tapados que passaram)</div>
          <div class="progresso"><div style="width:{pct(s.de_perto.feitas, s.de_perto.total).toFixed(1)}%"></div></div>
        {/if}
        {#if s.texto_ligado && s.modelo_texto.pronto}
          {@const t = s.textos}
          <div class="meta" style="margin-top:10px">Texto: {numero(t.feitas)} de {numero(t.total)} fotos lidas · {numero(t.com_texto)} com texto (prints e documentos)</div>
          <div class="progresso"><div style="width:{pct(t.feitas, t.total).toFixed(1)}%"></div></div>
        {/if}
        {#if s.reforco_ligado}
          <div class="meta" style="margin-top:10px">IA reforçada: {#if s.modelo_reforco.pronto}{numero(s.reforco.feitas)} de {numero(s.reforco.total)} fotos lidas{:else if s.download.rodando}baixando o modelo…{:else}o modelo ainda não baixou (começa sozinho com o app aberto) <button class="link-sutil" onclick={baixar}>Baixar agora</button>{/if}</div>
          {#if s.modelo_reforco.pronto}<div class="progresso"><div style="width:{pct(s.reforco.feitas + s.reforco.erros, s.reforco.total).toFixed(1)}%"></div></div>{/if}
        {/if}
        <p class="meta">Quer mais rápido ou mais leve? <a href="#/desempenho">Escolha em Desempenho</a>.</p>
        <p class="meta">Tudo o que a IA já leu fica guardado: fechar ou atualizar o app não apaga nada.</p>
        <div class="acoes" style="justify-content:flex-start">
          {#if f.feitas}<button class="btn" onclick={() => ir("explorar")}><Icone nome="busca" tamanho={18} />Experimentar a busca</button>{/if}
          {#if s.rostos_ligado && s.rostos.pessoas}<button class="btn sec" onclick={() => ir("pessoas")}><Icone nome="pessoa" tamanho={18} />Ver as pessoas</button>{/if}
          {#if s.texto_ligado && s.textos.com_texto}<button class="btn sec" onclick={() => ir("textos")}><Icone nome="texto" tamanho={18} />Prints e documentos</button>{/if}
        </div>
      {/if}
      <label class="linha-ia" style="margin-top:14px">
        <input type="checkbox" checked={s.placa} onchange={(e) => mudar({ placa: e.currentTarget.checked })} />
        <div>Usar a placa de vídeo <span class="meta">({s.onde ? "agora: " + s.onde : "—"})</span>
          <div class="meta">O app testa cada IA e só usa a placa onde ela ganha e acerta. Veja em <a href="#/desempenho">Desempenho</a>.</div></div>
      </label>
    </div>
    <CartaoAprimorar />
    {#if diario}
      <div class="cartao ia-cartao" style="margin-top:16px">
        <h3 style="margin-top:0">O que a IA fez sozinha</h3>
        {#if diario.limiar_rosto !== diario.limiar_padrao}<p class="meta">Com as suas respostas, ela ficou {diario.limiar_rosto < diario.limiar_padrao ? "mais confiante" : "mais cuidadosa"} para reconhecer rostos.</p>{/if}
        {#each diario.acoes as a (a.id)}
          <div class="linha-diario">
            {#each a.rostos as r (r)}<img src="/api/rostos/{r}/imagem" alt="" />{/each}
            <div style="flex:1">Juntou {numero(a.quantos)} {a.quantos === 1 ? "rosto" : "rostos"} em <a href="#/pessoa/{a.pessoa_id}">{a.nome || "uma pessoa sem nome"}</a> <span class="meta">{a.feito_em.slice(0, 16)}</span></div>
            <button class="btn sec pequeno" onclick={() => desfazer(a)}>Desfazer</button>
          </div>
        {:else}<p class="meta">Nada ainda. Quando ela juntar pessoas repetidas sem perguntar, aparece aqui.</p>{/each}
      </div>
    {/if}
  {/if}
</div>
