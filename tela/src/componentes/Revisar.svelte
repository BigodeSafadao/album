<script>
  // "É a minha moto?" / "É a Ana?": uma foto por vez, É, Não é ou "?". Serve para itens e para pessoas.
  // O "?" guarda a foto em "Em dúvida": lá ela aparece grande, com zoom, ao lado de quem ela pode ser. Só o que VOCÊ
  // decide (É / Não é) ensina a IA; o "?" não ensina nada.
  import { onMount } from "svelte";
  import Icone from "./Icone.svelte";
  import { api, miniatura, post } from "../lib/api.js";
  import { avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  // base: "/api/itens/3" ou "/api/pessoas/5"; rosto: mostra também o recorte do rosto; calma: abre em "Em dúvida"
  let { base, pergunta, rosto = false, calma: comecarCalma = false, aoFechar } = $props();
  let calma = $state(comecarCalma);
  let fila = $state([]), total = $state(0), talvez = $state(0), feitas = $state(0), carregando = $state(true), ocupado = $state(false);
  let anteriores = $state([]), exemplos = $state([]), emVolta = $state([]), espiando = $state(null);
  let zoom = $state(false), origem = $state("50% 50%");
  let puladas = new Set();

  async function buscar() {
    const r = await api(`${base}/duvidas?n=100${calma ? "&talvez=true" : ""}`);
    const nova = r.fila.filter((f) => !puladas.has(f.id));
    total = Math.max(0, r.total - (r.fila.length - nova.length)); talvez = r.talvez; fila = nova.slice(0, 12);
    fila.slice(0, 4).forEach((f) => { new Image().src = miniatura(f.midia_id, "p"); });
  }
  onMount(async () => {
    try { await buscar(); } catch (e) { avisar(e.message); }
    carregando = false;
    if (rosto) api(`${base}/rostos`).then((r) => (exemplos = r.rostos)).catch(() => {});
  });
  const atual = $derived(fila[0]);
  const midiaAtual = $derived(atual ? atual.midia_id : null);
  $effect(() => {
    const m = midiaAtual;
    zoom = false; espiando = null; emVolta = [];
    if (m && calma) api(`/api/midias/${m}/em-volta`).then((r) => { if (m === midiaAtual) emVolta = r.ids; }).catch(() => {});
  });
  async function trocar(para) {
    if (ocupado || calma === para) return;
    calma = para; anteriores = []; puladas = new Set(); fila = []; carregando = true;
    try { await buscar(); } catch (e) { avisar(e.message); }
    carregando = false;
  }

  // resposta: "sim" | "nao" | "talvez" | "pular"
  async function responder(resposta) {
    const f = fila[0];
    if (!f || ocupado) return;
    if (calma && resposta === "talvez") resposta = "pular";      // já está em dúvida: fica para depois
    ocupado = true;
    try {
      if (resposta === "pular") puladas.add(f.id);
      else {
        await post(`${base}/responder`, resposta === "talvez" ? { ids: [f.id], talvez: true } : { ids: [f.id], sim: resposta === "sim" });
        feitas++;
      }
      anteriores = [...anteriores, { f, pulada: resposta === "pular" }];
      await buscar();                       // cada resposta já muda a ordem da fila
    } catch (e) { avisar(e.message); }
    ocupado = false;
  }
  async function voltar() {
    const a = anteriores[anteriores.length - 1];
    if (!a || ocupado) return;
    ocupado = true;
    try {
      if (a.pulada) puladas.delete(a.f.id);
      else { await post(`${base}/responder`, calma ? { ids: [a.f.id], talvez: true } : { ids: [a.f.id], sim: null }); feitas--; }
      anteriores = anteriores.slice(0, -1);
      await buscar();
      fila = [a.f, ...fila.filter((x) => x.id !== a.f.id)];
    } catch (e) { avisar(e.message); }
    ocupado = false;
  }
  function fechar() { if (feitas) dadosMudaram(); aoFechar(); }
  function ampliar(e) {
    const q = e.currentTarget.getBoundingClientRect();
    origem = `${((e.clientX - q.left) / q.width) * 100}% ${((e.clientY - q.top) / q.height) * 100}%`;
    zoom = !zoom;
  }
  function moverZoom(e) {
    if (!zoom) return;
    const q = e.currentTarget.getBoundingClientRect();
    origem = `${((e.clientX - q.left) / q.width) * 100}% ${((e.clientY - q.top) / q.height) * 100}%`;
  }
  function tecla(e) {
    const k = e.key.toLowerCase();
    const faz = { escape: fechar, s: () => responder("sim"), n: () => responder("nao"), "?": () => responder("talvez"), d: () => responder("talvez"),
                  arrowright: () => responder("pular"), z: voltar }[k];
    if (!faz || e.ctrlKey || e.metaKey) return;
    e.preventDefault(); e.stopPropagation(); faz();
  }
</script>

<svelte:window onkeydowncapture={tecla} />

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) fechar(); }}>
  <div class="modal revisar" class:calma role="dialog" aria-modal="true" aria-label={pergunta}>
    <div class="m-cab revisar-cab"><h3>{pergunta}</h3>
      {#if talvez || calma}
        <div class="revisar-abas">
          <button class:ativa={!calma} onclick={() => trocar(false)}>Rápida</button>
          <button class:ativa={calma} onclick={() => trocar(true)}>Em dúvida ({numero(talvez)})</button>
        </div>
      {/if}
      <span class="espaco" style="flex:1"></span>
      <button class="icone" title="Fechar (Esc)" onclick={fechar}><Icone nome="fechar" /></button></div>
    {#if atual}
      <div class="revisar-foto">
        <button class="revisar-zoom" class:zoom title={zoom ? "Clique para voltar" : "Clique para aproximar"} aria-label="Aproximar a foto"
                onclick={ampliar} onmousemove={moverZoom}>
          <img src={miniatura(espiando || atual.midia_id, "p")} alt="" style="transform-origin:{origem}" /></button>
        {#if rosto && !zoom && !espiando}<img class="revisar-rosto" src="/api/rostos/{atual.id}/imagem" alt="Rosto" />{/if}
      </div>
      {#if exemplos.length}
        <div class="revisar-exemplos"><span class="meta">Compare com:</span>
          {#each exemplos as r (r)}<img src="/api/rostos/{r}/imagem" alt="" />{/each}</div>
      {/if}
      {#if calma && emVolta.length}
        <div class="revisar-exemplos quadradas"><span class="meta">Mesma hora:</span>
          {#each emVolta as m (m)}<button class:ativa={espiando === m} title="Ver esta (clique de novo para voltar)"
            onclick={() => { zoom = false; espiando = espiando === m ? null : m; }}><img src={miniatura(m)} alt="" /></button>{/each}</div>
      {/if}
      <div class="revisar-botoes">
        <button class="btn sec" disabled={ocupado} onclick={() => responder("nao")} title="Tecla N"><Icone nome="fechar" tamanho={20} />Não é</button>
        <button class="btn sec" disabled={ocupado} onclick={() => responder("talvez")}
                title={calma ? "Deixar para depois (tecla ?)" : "Não dá para saber: guarda para olhar com calma (tecla ? ou D)"}><Icone nome="ajuda" tamanho={20} />{calma ? "Depois" : "Não sei"}</button>
        <button class="btn" disabled={ocupado} onclick={() => responder("sim")} title="Tecla S"><Icone nome="check" tamanho={20} />É</button>
      </div>
    {:else}
      <p class="revisar-vazio">{carregando ? "Procurando…" : calma ? "Nada em dúvida por aqui." : feitas ? "Pronto, não há mais dúvidas por enquanto." : "Nenhuma foto para revisar agora."}</p>
      {#if !carregando && !calma && talvez}<p style="text-align:center;margin:-28px 0 20px"><button class="btn sec" onclick={() => trocar(true)}>Ver as {numero(talvez)} em dúvida</button></p>{/if}
    {/if}
    <div class="m-rodape revisar-pe">
      <span class="meta">{feitas ? `${numero(feitas)} respondida${feitas === 1 ? "" : "s"} · ` : ""}{numero(total)} {calma ? "em dúvida" : "para revisar"}</span>
      <span class="espaco" style="flex:1"></span>
      {#if anteriores.length}<button class="link-sutil" onclick={voltar} title="Tecla Z">Voltar uma</button>{/if}
      {#if atual && !calma}<button class="link-sutil" onclick={() => responder("pular")} title="Seta para a direita">Pular</button>{/if}
    </div>
  </div>
</div>
