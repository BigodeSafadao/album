<script>
  // Momentos: Neste dia, datas especiais, retrospectivas, períodos da vida, eventos e passeios.
  import Icone from "../componentes/Icone.svelte";
  import { comPrevia } from "../lib/cache.js";
  import { api, apagar, patch, post, miniatura } from "../lib/api.js";
  import { app, apresentar, avisar, ir } from "../lib/estado.svelte.js";
  import { numero, Prefs } from "../lib/util.js";
  let avisoLigado = $state(!Prefs.ler("avisos.desligado", false));
  function alternarAviso() {
    avisoLigado = !avisoLigado;
    Prefs.gravar("avisos.desligado", !avisoLigado);
    avisar(avisoLigado ? "O app vai lembrar de “Neste dia” e das datas especiais ao abrir" : "Sem aviso ao abrir o app");
  }

  const hoje = new Date().toLocaleDateString("sv-SE");
  let d = $state(null);
  let especiais = $state(null);        // diálogo "Datas especiais" aberto
  let novoEsp = $state({ nome: "", tipo: "aniversario", dia: "", mes: "", ano: "" });
  let periodo = $state(null);          // diálogo de período { id?, nome, inicio, fim }

  // Com prévia guardada: a tela aparece na hora ao abrir o app e é atualizada logo em seguida.
  async function carregar() { try { await comPrevia(`/api/momentos?hoje=${hoje}`, (r) => (d = r), api); } catch (e) { avisar(e.message); } }
  $effect(() => { app.versaoDados; carregar(); });

  let porAno = $derived.by(() => {
    const g = {};
    for (const m of (d ? d.momentos : [])) (g[m.inicio.slice(0, 4)] ||= []).push(m);
    return Object.entries(g).sort((a, b) => b[0].localeCompare(a[0]));
  });
  const ICONE = { evento: "fotos", passeio: "explorar", feriado: "momentos", especial: "bolo" };
  const ROTULO = { evento: "", passeio: "Passeio", feriado: "Feriado", especial: "Data especial" };
  const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  const curta = (iso) => `${+iso.slice(8, 10)} ${MESES[+iso.slice(5, 7) - 1]}`;
  const faixa = (m) => (m.inicio.slice(0, 10) === m.fim.slice(0, 10) ? curta(m.inicio) : `${curta(m.inicio)} – ${curta(m.fim)}`);
  const emQuanto = (n) => (n === 0 ? "hoje" : n === 1 ? "amanhã" : `em ${n} dias`);
  const TIPOS = { aniversario: "Aniversário", casamento: "Casamento", outro: "Outra data" };

  async function abrirEspeciais() { especiais = await api("/api/datas-especiais"); }
  async function salvarEspecial() {
    try {
      await post("/api/datas-especiais", { ...novoEsp, dia: +novoEsp.dia, mes: +novoEsp.mes, ano: novoEsp.ano ? +novoEsp.ano : null });
      novoEsp = { nome: "", tipo: "aniversario", dia: "", mes: "", ano: "" };
      especiais = await api("/api/datas-especiais"); carregar();
    } catch (e) { avisar(e.message); }
  }
  async function apagarEspecial(x) { await apagar(`/api/datas-especiais/${x.id}`); especiais = await api("/api/datas-especiais"); carregar(); }
  async function salvarPeriodo() {
    try {
      const corpo = { nome: periodo.nome, inicio: periodo.inicio, fim: periodo.fim || null };
      if (periodo.id) await patch(`/api/periodos/${periodo.id}`, corpo); else await post("/api/periodos", corpo);
      periodo = null; carregar();
    } catch (e) { avisar(e.message); }
  }
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div class="linha-topo">
    <h1>Momentos</h1>
    <div class="acoes" style="margin:0">
      <button class="icone" class:desligado={!avisoLigado} onclick={alternarAviso}
        title={avisoLigado ? "Aviso ao abrir o app: ligado (clique para desligar)" : "Aviso ao abrir o app: desligado (clique para ligar)"}><Icone nome="historia" /></button>
      <button class="btn sec" onclick={abrirEspeciais}><Icone nome="bolo" tamanho={18} />Datas especiais</button>
      <button class="btn sec" onclick={() => (periodo = { nome: "", inicio: "", fim: "" })}><Icone nome="periodo" tamanho={18} />Novo período da vida</button>
    </div>
  </div>

  {#if d}
    {#if d.neste_dia.anos.length}
      <h2 class="titulo-secao"><Icone nome="historia" tamanho={20} />{d.neste_dia.modo === "dia" ? "Neste dia" : "Nesta semana"}</h2>
      <div class="cartoes-neste-dia grandes">
        {#each d.neste_dia.anos as a (a.ano)}
          <button class="lembranca" style="background-image:url({miniatura(a.capa_id, 'p')})"
                  onclick={() => apresentar({ ids: a.ids, titulo: a.rotulo, subtitulo: `${d.neste_dia.modo === "dia" ? "Neste dia" : "Nesta semana"}, em ${a.ano}`, chave: "neste-dia" })}>
            <span class="txt"><b>{a.rotulo}</b><small>{a.ano} · {a.total} fotos</small></span>
          </button>
        {/each}
      </div>
    {/if}

    {#if d.proximas.length}
      <h2 class="titulo-secao"><Icone nome="bolo" tamanho={20} />Chegando</h2>
      <div class="chips-proximas">
        {#each d.proximas as p (p.id)}
          <div class="chip-proxima"><b>{p.titulo}</b><span>{emQuanto(p.faltam)}{p.fotos_anteriores ? ` · ${p.fotos_anteriores} fotos de outros anos` : ""}</span></div>
        {/each}
      </div>
    {/if}

    {#if d.retrospectivas.length}
      <h2 class="titulo-secao"><Icone nome="slides" tamanho={20} />Retrospectivas</h2>
      <div class="grade-albuns series">
        {#each d.retrospectivas as r (r.ano)}
          <a class="album-cartao serie" href="#/retrospectiva/{r.ano}">
            <div class="capa retro" style={r.capa_id ? `background-image:url(${miniatura(r.capa_id, "p")})` : ""}><span class="ano-retro">{r.ano}</span></div>
            <div class="nome">Seu {r.ano}</div>
            <div class="meta">{numero(r.total)} fotos e vídeos</div>
          </a>
        {/each}
      </div>
    {/if}

    {#if d.periodos.length}
      <h2 class="titulo-secao"><Icone nome="periodo" tamanho={20} />Períodos da vida</h2>
      <div class="grade-albuns">
        {#each d.periodos as p (p.id)}
          <a class="album-cartao" href="#/periodo/{p.id}">
            <div class="capa" style={p.capa_id ? `background-image:url(${miniatura(p.capa_id)})` : ""}>{#if !p.capa_id}<Icone nome="periodo" tamanho={44} />{/if}</div>
            <div class="nome">{p.nome}</div>
            <div class="meta">{p.inicio.slice(0, 4)}{p.fim ? (p.fim.slice(0, 4) !== p.inicio.slice(0, 4) ? "–" + p.fim.slice(0, 4) : "") : " até hoje"} · {numero(p.quantidade)} itens</div>
          </a>
        {/each}
      </div>
    {/if}

    <h2 class="titulo-secao"><Icone nome="momentos" tamanho={20} />Eventos e passeios</h2>
    {#if !d.momentos.length}
      <p class="sub">O app ainda não achou momentos: eles aparecem quando há muitas fotos de câmera/celular num dia, em dias seguidos ou num feriado. Prints e imagens baixadas não contam.</p>
    {/if}
    {#each porAno as [ano, lista] (ano)}
      <h3 class="ano-momentos">{ano}</h3>
      <div class="grade-momentos">
        {#each lista as m (m.id)}
          <a class="momento-cartao" href="#/momento/{m.id}">
            <div class="capa" style={m.capa_id ? `background-image:url(${miniatura(m.capa_id, "p")})` : ""}>
              {#if ROTULO[m.tipo]}<span class="selo-momento"><Icone nome={ICONE[m.tipo]} tamanho={14} />{ROTULO[m.tipo]}</span>{/if}
            </div>
            <div class="nome" title={m.titulo}>{m.titulo}</div>
            <div class="meta">{faixa(m)} · {numero(m.quantidade)} fotos</div>
          </a>
        {/each}
      </div>
    {/each}
  {/if}
</div>

{#if especiais}
  <div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) especiais = null; }}>
    <div class="modal" style="width:min(560px,94vw)" role="dialog" aria-modal="true">
      <div class="m-cab"><h3>Datas especiais</h3><div class="caminho">Aniversários e outras datas que se repetem todo ano. As fotos desses dias viram momentos com o nome certo.</div></div>
      <div class="corpo-opcoes">
        {#each especiais as x (x.id)}
          <div class="linha-excluida"><Icone nome="bolo" tamanho={18} /><span><b>{x.nome}</b> · {String(x.dia).padStart(2, "0")}/{String(x.mes).padStart(2, "0")}{x.ano ? "/" + x.ano : ""}
            <span class="meta">{x.faltam != null ? " · " + emQuanto(x.faltam) : ""}</span></span>
            <button class="icone pequeno" title="Apagar" onclick={() => apagarEspecial(x)}><Icone nome="fechar" tamanho={18} /></button></div>
        {/each}
        {#if !especiais.length}<p class="meta">Nenhuma ainda.</p>{/if}
        <div class="rotulo">Adicionar</div>
        <form class="form-especial" onsubmit={(e) => { e.preventDefault(); salvarEspecial(); }}>
          <input class="campo" placeholder="Nome (ex.: Aniversário da Mãe)" bind:value={novoEsp.nome} />
          <div class="linha-campos">
            <label>Tipo<select class="campo" bind:value={novoEsp.tipo}>{#each Object.entries(TIPOS) as [v, n]}<option value={v}>{n}</option>{/each}</select></label>
            <label>Dia<input class="campo" type="number" min="1" max="31" bind:value={novoEsp.dia} /></label>
            <label>Mês<input class="campo" type="number" min="1" max="12" bind:value={novoEsp.mes} /></label>
            <label>Ano (opcional)<input class="campo" type="number" min="1900" bind:value={novoEsp.ano} placeholder="p/ contar anos" /></label>
          </div>
          <button class="btn" type="submit" disabled={!novoEsp.nome.trim() || !novoEsp.dia || !novoEsp.mes}>Adicionar</button>
        </form>
      </div>
      <div class="m-rodape"><button class="btn sec" onclick={() => (especiais = null)}>Fechar</button></div>
    </div>
  </div>
{/if}

{#if periodo}
  <div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) periodo = null; }}>
    <div class="modal" style="width:min(480px,94vw)" role="dialog" aria-modal="true">
      <div class="m-cab"><h3>{periodo.id ? "Editar período" : "Novo período da vida"}</h3><div class="caminho">Um capítulo da sua vida, ex.: “Faculdade”, “Morando em Campinas”.</div></div>
      <form class="corpo-opcoes" onsubmit={(e) => { e.preventDefault(); salvarPeriodo(); }}>
        <label class="rotulo">Nome<input class="campo" bind:value={periodo.nome} /></label>
        <div class="linha-campos">
          <label>Começo<input class="campo" type="date" bind:value={periodo.inicio} /></label>
          <label>Fim (vazio = até hoje)<input class="campo" type="date" bind:value={periodo.fim} /></label>
        </div>
        <div class="m-rodape" style="padding:16px 0 0">
          <button type="button" class="btn sec" onclick={() => (periodo = null)}>Cancelar</button>
          <button class="btn" type="submit" disabled={!periodo.nome.trim() || !periodo.inicio}>Salvar</button>
        </div>
      </form>
    </div>
  </div>
{/if}
