<script>
  // "São a mesma pessoa?": a IA separou a mesma pessoa em duas (ângulo, óculos, celular na frente do rosto...).
  import { onMount } from "svelte";
  import Icone from "./Icone.svelte";
  import { api, patch, post } from "../lib/api.js";
  import { avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  let { aoFechar } = $props();
  let calma = $state(false), fila = $state([]), total = $state(0), talvez = $state(0), feitas = $state(0);
  let carregando = $state(true), ocupado = $state(false), anteriores = $state([]), puladas = new Set();
  const chave = (p) => [p.a.id, p.b.id].sort((x, y) => x - y).join("-");

  async function buscar() {
    const r = await api(`/api/pessoas/parecidas?n=30${calma ? "&talvez=true" : ""}`);
    const nova = r.fila.filter((p) => !puladas.has(chave(p)));
    fila = nova; total = Math.max(0, r.total - (r.fila.length - nova.length)); talvez = r.talvez;
  }
  async function recomecar(para) {
    calma = para; puladas = new Set(); anteriores = []; fila = []; carregando = true;
    try { await buscar(); } catch (e) { avisar(e.message); }
    carregando = false;
  }
  onMount(() => recomecar(false));
  const par = $derived(fila[0]);

  async function responder(resposta) {
    const p = fila[0];
    if (!p || ocupado) return;
    if (calma && resposta === "talvez") resposta = "pular";
    ocupado = true;
    try {
      let desfazer = null;
      if (resposta === "pular") { puladas.add(chave(p)); desfazer = async () => { puladas.delete(chave(p)); }; }
      else if (resposta === "sim") {
        const r = await post(`/api/pessoas/${p.a.id}/juntar`, { outra: p.b.id });
        desfazer = async () => {
          await post(`/api/pessoas/${p.a.id}/separar`, { rostos: r.vieram, nome: p.b.nome });
          if (!p.a.nome && p.b.nome) await patch(`/api/pessoas/${p.a.id}`, { nome: "" });
        };
      } else {
        await post("/api/pessoas/parecidas/resposta", { a: p.a.id, b: p.b.id, resposta });
        desfazer = () => post("/api/pessoas/parecidas/resposta", { a: p.a.id, b: p.b.id, resposta: calma ? "talvez" : "desfazer" });
      }
      if (resposta !== "pular") feitas++;
      anteriores = [...anteriores, { desfazer, conta: resposta !== "pular" }];
      await buscar();
    } catch (e) { avisar(e.message); await buscar().catch(() => {}); }
    ocupado = false;
  }
  async function voltar() {
    const a = anteriores[anteriores.length - 1];
    if (!a || ocupado) return;
    ocupado = true;
    try { await a.desfazer(); if (a.conta) feitas--; anteriores = anteriores.slice(0, -1); await buscar(); } catch (e) { avisar(e.message); }
    ocupado = false;
  }
  function fechar() { if (feitas || anteriores.length) dadosMudaram(); aoFechar(); }
  function tecla(e) {
    const faz = { escape: fechar, s: () => responder("sim"), n: () => responder("nao"), "?": () => responder("talvez"), d: () => responder("talvez"),
                  arrowright: () => responder("pular"), z: voltar }[e.key.toLowerCase()];
    if (!faz || e.ctrlKey || e.metaKey) return;
    e.preventDefault(); e.stopPropagation(); faz();
  }
</script>

<svelte:window onkeydowncapture={tecla} />

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) fechar(); }}>
  <div class="modal revisar" role="dialog" aria-modal="true" aria-label="São a mesma pessoa?">
    <div class="m-cab revisar-cab"><h3>São a mesma pessoa?</h3>
      {#if talvez || calma}
        <div class="revisar-abas">
          <button class:ativa={!calma} onclick={() => recomecar(false)}>Rápida</button>
          <button class:ativa={calma} onclick={() => recomecar(true)}>Em dúvida ({numero(talvez)})</button>
        </div>
      {/if}
      <span class="espaco" style="flex:1"></span>
      <button class="icone" title="Fechar (Esc)" onclick={fechar}><Icone nome="fechar" /></button></div>
    {#if par}
      <div class="par-pessoas">
        {#each [par.a, par.b] as p (p.id)}
          <div class="lado-par">
            <b>{p.nome || "Sem nome"}</b><small class="meta">{numero(p.fotos)} {p.fotos === 1 ? "foto" : "fotos"}</small>
            <div class="rostos-par">{#each p.rostos as r (r)}<img src="/api/rostos/{r}/imagem" alt="" />{/each}</div>
          </div>
        {/each}
      </div>
      <div class="revisar-botoes">
        <button class="btn sec" disabled={ocupado} onclick={() => responder("nao")} title="Tecla N"><Icone nome="fechar" tamanho={20} />Não são</button>
        <button class="btn sec" disabled={ocupado} onclick={() => responder("talvez")} title="Tecla ? ou D"><Icone nome="ajuda" tamanho={20} />{calma ? "Depois" : "Não sei"}</button>
        <button class="btn" disabled={ocupado} onclick={() => responder("sim")} title="Tecla S"><Icone nome="check" tamanho={20} />São a mesma</button>
      </div>
    {:else}
      <p class="revisar-vazio">{carregando ? "Procurando…" : calma ? "Nada em dúvida por aqui." : "Nenhuma pessoa repetida para conferir agora."}</p>
    {/if}
    <div class="m-rodape revisar-pe">
      <span class="meta">{feitas ? `${numero(feitas)} respondida${feitas === 1 ? "" : "s"} · ` : ""}{numero(total)} para conferir</span>
      <span class="espaco" style="flex:1"></span>
      {#if anteriores.length}<button class="link-sutil" onclick={voltar} title="Tecla Z">Voltar uma</button>{/if}
      {#if par && !calma}<button class="link-sutil" onclick={() => responder("pular")} title="Seta para a direita">Pular</button>{/if}
    </div>
  </div>
</div>
