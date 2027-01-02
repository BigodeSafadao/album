<script>
  // Arrumação de 5 minutos: uma pergunta por vez, de tipos variados. Cada resposta vale na hora e dá para voltar.
  import { onDestroy } from "svelte";
  import Icone from "../componentes/Icone.svelte";
  import { api, miniatura, patch, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { criarLista } from "../lib/lista.js";
  import { digitando, numero, tamanho } from "../lib/util.js";

  const POR_VEZ = 20;
  let lista = $state(null), i = $state(0), total = $state(0), feitas = $state(0), ocupado = $state(false), pilha = $state([]);
  let nome = $state(""), nomes = $state([]), ver = $state(false), campo = $state(null), mudou = false;
  let pessoasDe = $state({});          // rostos de comparação, por pessoa
  const atual = $derived(lista ? lista[i] : null);

  async function carregar() {
    lista = null; i = 0; pilha = []; feitas = 0;
    try {
      const r = await api(`/api/arrumar?n=${POR_VEZ}`);
      lista = r.lista; total = r.total;
      nomes = (await api("/api/pessoas")).pessoas.filter((p) => p.nome).map((p) => p.nome);
    } catch (e) { avisar(e.message); lista = []; }
  }
  carregar();
  onDestroy(() => { if (mudou) dadosMudaram(); });
  $effect(() => {
    const a = atual;
    nome = ""; ver = false;
    if (!a) return;
    if (a.tipo === "quem") queueMicrotask(() => campo && campo.focus());
    if (a.tipo === "pessoa" && !pessoasDe[a.id]) api(`/api/pessoas/${a.id}/rostos`).then((r) => (pessoasDe[a.id] = r.rostos)).catch(() => {});
    for (const x of lista.slice(i + 1, i + 3)) if (x.midia_id && x.tipo !== "intima") new Image().src = miniatura(x.midia_id, "p");
  });

  // fazer: a resposta. desfazer: como voltar atrás (sem ele, a pergunta não tem volta).
  async function responder(fazer, desfazer = null, pulou = false) {
    if (ocupado || !atual) return;
    ocupado = true;
    try {
      const r = await fazer();
      if (r === false) { ocupado = false; return; }
      mudou = true;
      if (!pulou) feitas++;
      pilha = [...pilha, { desfazer, pulou }];
      i++;
    } catch (e) {
      if (e.status === 404) { pilha = [...pilha, { desfazer: null, pulou: true }]; i++; }        // já não existe mais: segue
      else avisar(e.message);
    }
    ocupado = false;
  }
  async function voltar() {
    const p = pilha[pilha.length - 1];
    if (!p || !p.desfazer || ocupado) return;
    ocupado = true;
    try { await p.desfazer(); pilha = pilha.slice(0, -1); i--; if (!p.pulou) feitas--; } catch (e) { avisar(e.message); }
    ocupado = false;
  }
  const pular = () => { const c = atual.chave; return responder(() => post("/api/arrumar/pular", { chave: c }), () => post("/api/arrumar/pular", { chave: c, desfazer: true }), true); };

  function darNome(juntar = false) {
    const a = atual, n = nome.trim();
    if (!n) return;
    return responder(async () => {
      try { await patch(`/api/pessoas/${a.id}`, { nome: n, juntar_se_existir: juntar }); if (!nomes.includes(n)) nomes = [...nomes, n]; }
      catch (e) {
        if (e.status !== 409 || !e.dados) throw e;
        app.dialogo = { tipo: "confirmar", titulo: `É a mesma pessoa que ${e.dados.nome}?`, botao: "É a mesma", texto: `As fotos das duas ficam juntas em ${e.dados.nome}.`, aoConfirmar: () => { darNome(true); } };
        return false;
      }
    }, juntar ? null : () => patch(`/api/pessoas/${a.id}`, { nome: "" }));
  }
  const naoConheco = () => { const a = atual; return responder(() => patch(`/api/pessoas/${a.id}`, { oculta: true }), () => patch(`/api/pessoas/${a.id}`, { oculta: false })); };
  function simNao(sim) {
    const a = atual;
    if (a.tipo === "intima") return responder(() => post("/api/privacidade/responder", { ids: [a.midia_id], sim }), () => post("/api/privacidade/responder", { ids: [a.midia_id], sim: null }));
    const rota = a.tipo === "pessoa" ? `/api/pessoas/${a.id}/responder` : `/api/itens/${a.id}/responder`, ids = [a.tipo === "pessoa" ? a.rosto : a.midia_id];
    return responder(() => post(rota, { ids, sim }), () => post(rota, { ids, sim: null }));
  }
  function ficarCom(f) {
    const a = atual, outras = a.fotos.filter((x) => x.id !== f.id).map((x) => x.id);
    return responder(() => post("/api/iguais/limpar", { melhor: f.id, ids: outras, confirmar: true }), () => post("/api/midias/acao", { ids: outras, acao: "restaurar" }));
  }
  const naoSaoIguais = () => { const a = atual; return responder(() => post("/api/iguais/nao", { ids: a.fotos.map((f) => f.id) })); };

  const PERGUNTA = $derived(!atual ? "" : atual.tipo === "quem" ? "Quem é?" : atual.tipo === "pessoa" ? `É ${atual.nome}?` : atual.tipo === "item" ? `É “${atual.nome}”?`
    : atual.tipo === "iguais" ? "Qual fica?" : "Isto é íntimo?");
  const AJUDA = $derived(!atual ? "" : { quem: `Aparece em ${numero(atual.fotos)} fotos.`, pessoa: "A IA não tem certeza.", item: "A IA não tem certeza.",
    iguais: "Parecem a mesma foto. As outras vão para a lixeira, e dá para voltar em 30 dias.", intima: "Sim: vai para a Pasta trancada. Não: aparece normalmente, e a IA aprende." }[atual.tipo]);

  function tecla(e) {
    if (app.visor || app.dialogo || !atual || e.ctrlKey || e.metaKey || e.altKey) return;
    if (digitando(e)) { if (e.key === "Escape") e.target.blur(); return; }
    const k = e.key.toLowerCase(), sn = ["pessoa", "item", "intima"].includes(atual.tipo);
    if (k === "arrowright") pular();
    else if (k === "z") voltar();
    else if (k === "s" && sn) simNao(true);
    else if (k === "n" && sn) simNao(false);
    else if (atual.tipo === "iguais" && /^[1-9]$/.test(k) && atual.fotos[+k - 1]) ficarCom(atual.fotos[+k - 1]);
    else return;
    e.preventDefault();
  }
  const abrir = (ids, n) => { app.visor = { grade: Object.assign(criarLista(ids.map((id) => [id, null, 0, 0, 0, null, null, 0])), { sequencia: false }), chave: "lista", i: n }; };
</script>

<svelte:window onkeydown={tecla} />

<div class="tela-pagina arrumar" style="position:absolute;inset:0">
  <div class="topo-arr">
    <button class="icone" title="Voltar" onclick={() => history.length > 1 ? history.back() : ir("ferramentas")}><Icone nome="voltar" /></button>
    <h1>Arrumação de 5 minutos</h1>
    {#if lista && lista.length}<span class="conta">{Math.min(i + 1, lista.length)} de {lista.length}</span>{/if}
  </div>
  {#if lista && lista.length}<div class="barra-arr"><i style="transform:scaleX({i / lista.length})"></i></div>{/if}

  {#if !lista}<div class="meio"><span class="giro"></span></div>
  {:else if atual}
    {#key atual.chave}
      <section class="carta">
        <h2>{PERGUNTA}</h2><p class="meta">{AJUDA}</p>

        {#if atual.tipo === "quem"}
          <div class="rostos-arr">{#each atual.rostos as r (r)}<img src="/api/rostos/{r}/imagem" alt="" />{/each}</div>
          <form onsubmit={(e) => { e.preventDefault(); darNome(); }}>
            <input class="campo" bind:this={campo} bind:value={nome} placeholder="Nome" maxlength="60" list="nomes-arr" autocomplete="off" />
            <datalist id="nomes-arr">{#each nomes as n (n)}<option value={n}></option>{/each}</datalist>
            <button class="btn" disabled={ocupado || !nome.trim()}>Guardar</button>
          </form>
          <div class="botoes"><button class="btn sec" disabled={ocupado} onclick={naoConheco} title="Sai da lista de Pessoas. As fotos ficam.">Não conheço</button></div>
        {:else if atual.tipo === "iguais"}
          <div class="iguais-arr">
            {#each atual.fotos.slice(0, 6) as f, k (f.id)}
              <div class="igual"><button class="foto" title="Ver grande" onclick={() => abrir(atual.fotos.map((x) => x.id), k)}><img src={miniatura(f.id, "p")} alt="" /></button>
                <span class="meta">{f.largura} × {f.altura} · {tamanho(f.tamanho)}{f.melhor ? " · a melhor" : ""}</span>
                <button class="btn {f.melhor ? "" : "sec"}" disabled={ocupado} onclick={() => ficarCom(f)}>Fica esta</button></div>
            {/each}
          </div>
          <div class="botoes"><button class="btn sec" disabled={ocupado} onclick={naoSaoIguais}>Não são a mesma: ficam todas</button></div>
        {:else}
          <div class="foto-arr" class:fechada={atual.tipo === "intima" && !ver}>
            <button class="foto" title={atual.tipo === "intima" && !ver ? null : "Ver grande"} onclick={() => atual.tipo === "intima" && !ver ? (ver = true) : abrir([atual.midia_id], 0)}><img src={miniatura(atual.midia_id, "p")} alt="" />
              {#if atual.tipo === "intima" && !ver}<span><Icone nome="olho" tamanho={22} />Clique para ver</span>{/if}</button>
            {#if atual.tipo === "pessoa"}<img class="rosto-arr" src="/api/rostos/{atual.rosto}/imagem" alt="Rosto" />{/if}
          </div>
          {#if atual.tipo === "pessoa" && pessoasDe[atual.id]}<div class="comparar"><span class="meta">Compare com:</span>{#each pessoasDe[atual.id].slice(0, 5) as r (r)}<img src="/api/rostos/{r}/imagem" alt="" />{/each}</div>{/if}
          <div class="botoes"><button class="btn sec" disabled={ocupado} title="Tecla N" onclick={() => simNao(false)}><Icone nome="fechar" tamanho={20} />{atual.tipo === "intima" ? "Não" : "Não é"}</button>
            <button class="btn" disabled={ocupado} title="Tecla S" onclick={() => simNao(true)}><Icone nome="check" tamanho={20} />{atual.tipo === "intima" ? "Sim" : "É"}</button></div>
        {/if}
      </section>
    {/key}
    <div class="pe"><button class="link-sutil" disabled={!pilha.length || !pilha[pilha.length - 1].desfazer} onclick={voltar} title="Tecla Z">Voltar uma</button>
      <button class="link-sutil" onclick={pular} title="Seta para a direita. Volto a perguntar em 3 semanas.">Pular</button></div>
  {:else}
    <div class="meio fim"><span class="selo"><Icone nome="check" tamanho={38} /></span>
      <h2>{feitas ? `Pronto: ${numero(feitas)} ${feitas === 1 ? "resposta" : "respostas"}` : "Nada para arrumar agora"}</h2>
      <p class="meta">{feitas ? "Já valeu tudo, e a IA aprendeu com você." : "Quando a IA tiver dúvidas, elas aparecem aqui."}</p>
      <div class="botoes">{#if total > lista.length}<button class="btn" onclick={carregar}>Mais {Math.min(POR_VEZ, total - lista.length)}</button>{/if}
        <button class="btn sec" onclick={() => ir("inicio")}>Ir para o Início</button></div></div>
  {/if}
</div>

<style>
  .topo-arr { display: flex; align-items: center; gap: 10px; } .topo-arr h1 { margin: 0; flex: 1; font-size: 22px; } .conta { color: var(--suave); font-variant-numeric: tabular-nums; }
  .barra-arr { height: 4px; border-radius: 4px; background: var(--painel2); margin: 14px 0 0; overflow: hidden; } .barra-arr i { display: block; height: 100%; background: var(--destaque); transform-origin: left; transition: transform .35s cubic-bezier(.22,.8,.24,1); }
  .carta { max-width: 900px; margin: 30px auto 0; display: flex; flex-direction: column; align-items: center; text-align: center; animation: vir .32s cubic-bezier(.22,.8,.24,1); }
  @keyframes vir { from { opacity: 0; transform: translateX(26px); } }
  h2 { font-size: 28px; font-weight: 400; margin: 0 0 6px; } .carta > p { margin: 0 0 22px; }
  .rostos-arr { display: flex; flex-wrap: wrap; justify-content: center; gap: 14px; margin-bottom: 26px; } .rostos-arr img { width: 118px; height: 118px; border-radius: 50%; object-fit: cover; background: var(--placeholder); }
  form { display: flex; gap: 10px; width: min(420px, 90%); } form .btn { flex: none; }
  .botoes { display: flex; gap: 12px; justify-content: center; margin-top: 20px; flex-wrap: wrap; } .botoes .btn { display: inline-flex; align-items: center; gap: 8px; }
  .foto { border: 0; padding: 0; background: none; cursor: zoom-in; display: block; position: relative; border-radius: 18px; overflow: hidden; } .foto img { display: block; max-width: 100%; }
  .foto-arr { position: relative; } .foto-arr .foto img { max-height: 48vh; transition: filter .3s, transform .3s; }
  .fechada .foto { cursor: pointer; } .fechada .foto img { filter: blur(34px); transform: scale(1.15); }
  .fechada .foto span { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; gap: 8px; color: #fff; font-size: 15px; text-shadow: 0 1px 6px #000; }
  .rosto-arr { position: absolute; right: -18px; bottom: -18px; width: 104px; height: 104px; border-radius: 50%; object-fit: cover; border: 4px solid var(--fundo); }
  .comparar { display: flex; align-items: center; gap: 8px; margin-top: 24px; } .comparar img { width: 52px; height: 52px; border-radius: 50%; object-fit: cover; }
  .iguais-arr { display: flex; flex-wrap: wrap; gap: 20px; justify-content: center; } .igual { display: flex; flex-direction: column; align-items: center; gap: 10px; max-width: 420px; } .igual .foto img { max-height: 38vh; }
  .pe { display: flex; justify-content: center; gap: 28px; margin: 26px 0 10px; } .pe button:disabled { opacity: .35; }
  .meio { display: grid; place-items: center; align-content: center; min-height: 60%; text-align: center; } .fim h2 { margin-top: 18px; }
  .selo { width: 78px; height: 78px; border-radius: 50%; display: grid; place-items: center; background: var(--destaque); color: var(--fundo); animation: selo .5s cubic-bezier(.2,1.4,.4,1); } @keyframes selo { from { transform: scale(0); } }
</style>
