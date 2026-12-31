<script>
  // "É a minha moto?" / "É a Ana?": uma foto por vez, É ou Não é. Serve para itens e para pessoas.
  import { onMount } from "svelte";
  import Icone from "./Icone.svelte";
  import { api, miniatura, post } from "../lib/api.js";
  import { avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  // base: "/api/itens/3" ou "/api/pessoas/5"; rosto: mostra também o recorte do rosto
  let { base, pergunta, rosto = false, aoFechar } = $props();
  let fila = $state([]), total = $state(0), feitas = $state(0), carregando = $state(true), ocupado = $state(false);
  let anteriores = $state([]);
  const puladas = new Set();

  async function buscar() {
    const r = await api(`${base}/duvidas?n=100`);
    const nova = r.fila.filter((f) => !puladas.has(f.id));
    total = Math.max(0, r.total - (r.fila.length - nova.length)); fila = nova.slice(0, 12);
    fila.slice(0, 4).forEach((f) => { new Image().src = miniatura(f.midia_id, "p"); });
  }
  onMount(async () => { try { await buscar(); } catch (e) { avisar(e.message); } carregando = false; });

  async function responder(sim) {
    const f = fila[0];
    if (!f || ocupado) return;
    ocupado = true;
    try {
      if (sim === null) puladas.add(f.id);
      else { await post(`${base}/responder`, { ids: [f.id], sim }); feitas++; }
      anteriores = [...anteriores, { f, pulada: sim === null }];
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
      else { await post(`${base}/responder`, { ids: [a.f.id], sim: null }); feitas--; }
      anteriores = anteriores.slice(0, -1);
      await buscar();
      fila = [a.f, ...fila.filter((x) => x.id !== a.f.id)];
    } catch (e) { avisar(e.message); }
    ocupado = false;
  }
  function fechar() { if (feitas) dadosMudaram(); aoFechar(); }
  function tecla(e) {
    const k = e.key.toLowerCase();
    const faz = { escape: fechar, s: () => responder(true), n: () => responder(false), arrowright: () => responder(null), z: voltar }[k];
    if (!faz || e.ctrlKey || e.metaKey) return;
    e.preventDefault(); e.stopPropagation(); faz();
  }
</script>

<svelte:window onkeydowncapture={tecla} />

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) fechar(); }}>
  <div class="modal revisar" role="dialog" aria-modal="true" aria-label={pergunta}>
    <div class="m-cab revisar-cab"><h3>{pergunta}</h3><span class="espaco" style="flex:1"></span>
      <button class="icone" title="Fechar (Esc)" onclick={fechar}><Icone nome="fechar" /></button></div>
    {#if fila.length}
      <div class="revisar-foto">
        <img src={miniatura(fila[0].midia_id, "p")} alt="" />
        {#if rosto}<img class="revisar-rosto" src="/api/rostos/{fila[0].id}/imagem" alt="Rosto" />{/if}
      </div>
      <div class="revisar-botoes">
        <button class="btn sec" disabled={ocupado} onclick={() => responder(false)} title="Tecla N"><Icone nome="fechar" tamanho={20} />Não é</button>
        <button class="btn" disabled={ocupado} onclick={() => responder(true)} title="Tecla S"><Icone nome="check" tamanho={20} />É</button>
      </div>
    {:else}
      <p class="revisar-vazio">{carregando ? "Procurando…" : feitas ? "Pronto, não há mais dúvidas por enquanto." : "Nenhuma foto para revisar agora."}</p>
    {/if}
    <div class="m-rodape revisar-pe">
      <span class="meta">{feitas ? `${numero(feitas)} respondida${feitas === 1 ? "" : "s"} · ` : ""}{numero(total)} para revisar</span>
      <span class="espaco" style="flex:1"></span>
      {#if anteriores.length}<button class="link-sutil" onclick={voltar} title="Tecla Z">Voltar uma</button>{/if}
      {#if fila.length}<button class="link-sutil" onclick={() => responder(null)} title="Seta para a direita">Pular</button>{/if}
    </div>
  </div>
</div>
