<script>
  // Corrigir a data de uma ou várias fotos (só no app: o arquivo no HD não muda).
  import { post } from "../lib/api.js";
  import { app, avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { numero } from "../lib/util.js";

  const d = app.dialogo;   // { tipo: "data", ids, data?, aoTerminar? }
  const n = d.ids.length;
  const base = (d.data || new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString()).slice(0, 16);
  let modo = $state("definir");
  let dia = $state(base.slice(0, 10));
  let hora = $state(base.slice(11, 16) || "12:00");
  let soDia = $state(false);
  let juntas = $state("manter");
  let sentido = $state(1);
  let dias = $state(0), horas = $state(0), minutos = $state(0);
  let salvando = $state(false);

  let resumo = $derived.by(() => {
    if (modo === "confirmar") return `${n > 1 ? "As datas ficam" : "A data fica"} como está e sai de “Datas para revisar”.`;
    if (modo === "deslocar") {
      const partes = [[dias, "dia"], [horas, "hora"], [minutos, "minuto"]].filter(([v]) => +v)
        .map(([v, u]) => `${v} ${u}${+v > 1 ? "s" : ""}`);
      return partes.length ? `${sentido > 0 ? "Adianta" : "Atrasa"} ${partes.join(", ")}.` : "Escolha quanto adiantar ou atrasar.";
    }
    return n > 1 && juntas === "manter" ? "A mais antiga vai para esta data; as outras andam junto, mantendo a ordem e a diferença entre elas."
      : `${n > 1 ? "Todas ficam" : "Fica"} com esta data${soDia ? "" : " e hora"}.`;
  });

  async function salvar() {
    const corpo = { ids: d.ids, modo };
    if (modo === "definir") {
      if (!dia) return avisar("Escolha o dia.");
      Object.assign(corpo, { data: `${dia}T${soDia ? "12:00" : hora || "12:00"}`, so_dia: soDia, mesmo_horario: juntas === "iguais" });
    } else if (modo === "deslocar") {
      corpo.segundos = sentido * ((+dias || 0) * 86400 + (+horas || 0) * 3600 + (+minutos || 0) * 60);
      if (!corpo.segundos) return avisar("Escolha quanto adiantar ou atrasar.");
    }
    salvando = true;
    try {
      const r = await post("/api/midias/data", corpo);
      app.dialogo = null;
      d.aoTerminar && d.aoTerminar();
      dadosMudaram();
      avisar(`Data corrigida (${numero(r.alteradas)} ${r.alteradas === 1 ? "item" : "itens"})`, {
        rotulo: "Desfazer",
        acao: async () => { await post("/api/midias/data/desfazer", { anteriores: r.anteriores }); dadosMudaram(); d.aoTerminar && d.aoTerminar(); },
      });
    } catch (e) { avisar(e.message, { ms: 6000 }); salvando = false; }
  }
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.dialogo = null; }}>
  <div class="modal dialogo-data" style="width:min(520px,94vw)" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>Corrigir a data</h3>
      <div class="caminho">{n === 1 ? "1 item" : `${numero(n)} itens selecionados`} · o arquivo no HD não é alterado</div></div>
    <div class="abas">
      <button class:ativa={modo === "definir"} onclick={() => (modo = "definir")}>Mudar para uma data</button>
      <button class:ativa={modo === "deslocar"} onclick={() => (modo = "deslocar")}>Adiantar ou atrasar</button>
      <button class:ativa={modo === "confirmar"} onclick={() => (modo = "confirmar")}>Já está certa</button>
    </div>
    <div class="corpo-data">
      {#if modo === "definir"}
        <div class="linha-campos">
          <label>Dia<input class="campo" type="date" bind:value={dia} max={new Date().toISOString().slice(0, 10)} /></label>
          {#if !soDia}<label>Hora<input class="campo" type="time" bind:value={hora} /></label>{/if}
        </div>
        <label class="marcar-opcao"><input type="checkbox" bind:checked={soDia} /> Só sei o dia (sem hora)</label>
        {#if n > 1}
          <label class="marcar-opcao"><input type="radio" bind:group={juntas} value="manter" /> Manter a ordem e a diferença entre elas</label>
          <label class="marcar-opcao"><input type="radio" bind:group={juntas} value="iguais" /> Todas com esta mesma data{soDia ? "" : " e hora"}</label>
        {/if}
      {:else if modo === "deslocar"}
        <div class="linha-campos">
          <label>&nbsp;<select class="campo" bind:value={sentido}><option value={1}>Adiantar (+)</option><option value={-1}>Atrasar (−)</option></select></label>
          <label>Dias<input class="campo" type="number" min="0" bind:value={dias} /></label>
          <label>Horas<input class="campo" type="number" min="0" bind:value={horas} /></label>
          <label>Minutos<input class="campo" type="number" min="0" bind:value={minutos} /></label>
        </div>
        <p class="meta">Útil quando a câmera estava com o relógio errado ou em outro fuso.</p>
      {/if}
      <p class="resumo-data">{resumo}</p>
    </div>
    <div class="m-rodape">
      <button class="btn sec" onclick={() => (app.dialogo = null)}>Cancelar</button>
      <button class="btn" disabled={salvando} onclick={salvar}>{modo === "confirmar" ? "Confirmar" : "Salvar"}</button>
    </div>
  </div>
</div>
