<script>
  // "Quem é?": você diz quem está nas fotos escolhidas (rosto tapado, de lado, ou que a IA trocou por outra pessoa).
  import { onMount } from "svelte";
  import { api, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  const d = app.dialogo;   // { tipo: "pessoa", ids, tirarDe, aoTerminar }
  let pessoas = $state([]), nome = $state(""), ocupado = $state(false);
  onMount(async () => {
    try { pessoas = (await api("/api/pessoas")).pessoas.filter((p) => p.id !== d.tirarDe); } catch (e) { avisar(e.message); }
  });
  const limpo = (t) => (t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase();
  let filtradas = $derived(pessoas.filter((p) => !limpo(nome) || limpo(p.nome).includes(limpo(nome))));
  async function marcar(p) {
    if (ocupado) return;
    ocupado = true;
    try {
      const corpo = { ids: d.ids, tirar_de: d.tirarDe || null };
      const r = p ? await post(`/api/pessoas/${p.id}/fotos`, corpo) : await post("/api/pessoas/marcar", { ...corpo, nome });
      app.dialogo = null;
      d.aoTerminar && d.aoTerminar();
      dadosMudaram();
      const quem = (p && p.nome) || nome.trim() || "esta pessoa";
      avisar(r.so_foto ? `Marcado como ${quem}. Em ${numero(r.so_foto)} foto(s) a IA não achou um rosto para aprender, mas elas já aparecem em ${quem}.`
                       : `Marcado como ${quem}: a IA aprendeu com ${d.ids.length === 1 ? "esta foto" : "estas fotos"}.`, { ms: 7000 });
    } catch (e) { avisar(e.message); }
    ocupado = false;
  }
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.dialogo = null; }}>
  <div class="modal" style="width:min(620px,94vw)" role="dialog" aria-modal="true" aria-label="Quem é?">
    <div class="m-cab"><h3>Quem é?</h3>
      <div class="caminho">{d.ids.length === 1 ? "Diga quem está nesta foto" : `Diga quem está nestas ${numero(d.ids.length)} fotos`}. A IA aprende com a sua resposta.</div></div>
    <form style="display:flex;gap:8px;padding:0 24px" onsubmit={(e) => { e.preventDefault(); if (nome.trim()) marcar(pessoas.find((p) => limpo(p.nome) === limpo(nome))); }}>
      <!-- svelte-ignore a11y_autofocus -->
      <input class="campo" style="flex:1" placeholder="Procurar ou escrever um nome novo" maxlength="60" bind:value={nome} autofocus />
      <button class="btn" type="submit" disabled={!nome.trim() || ocupado}>{pessoas.some((p) => limpo(p.nome) === limpo(nome)) ? "É" : "Criar"}</button>
    </form>
    <div class="grade-pessoas pequena">
      {#each filtradas as p (p.id)}
        <button class="cartao-pessoa" disabled={ocupado} onclick={() => marcar(p)}>
          <span class="circulo-grande">{#if p.capa}<img src="/api/rostos/{p.capa}/imagem" alt="" loading="lazy" />{/if}</span>
          <b>{p.nome || "Sem nome"}</b><small>{numero(p.fotos)} fotos</small>
        </button>
      {/each}
    </div>
    <div class="m-rodape"><button class="btn sec" onclick={() => (app.dialogo = null)}>Cancelar</button></div>
  </div>
</div>
