<script>
  // Cópias repetidas: a mesma foto em mais de um lugar. "Manter só uma" manda as outras para a
  // Lixeira do Windows (com confirmação, e nunca a última cópia).
  import Icone from "../componentes/Icone.svelte";
  import { api, post, miniatura } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { numero, tamanho } from "../lib/util.js";

  let tipo = $state("mesmo_hd");
  let resumo = $state(null);
  let grupos = $state([]), total = $state(0), carregando = $state(false);
  let marcadas = $state({});      // { arquivo_id: true } = apagar

  async function carregar(mais = false) {
    carregando = true;
    try {
      resumo = await api("/api/copias/resumo");
      const r = await api(`/api/copias?tipo=${tipo}&limite=40&deslocamento=${mais ? grupos.length : 0}`);
      total = r.total;
      grupos = mais ? [...grupos, ...r.grupos] : r.grupos;
      const m = mais ? { ...marcadas } : {};
      for (const g of r.grupos) for (const a of g.arquivos) m[a.id] = tipo === "mesmo_hd" && !a.sugerida;
      marcadas = m;
    } catch (e) { avisar(e.message); }
    carregando = false;
  }
  $effect(() => { tipo; carregar(); });

  function manterSo(g, a) { const m = { ...marcadas }; for (const x of g.arquivos) m[x.id] = x.id !== a.id; marcadas = m; }
  const doGrupo = (g) => g.arquivos.filter((a) => marcadas[a.id]);

  async function apagar(ids, titulo, extra = "") {
    try {
      const plano = await post("/api/copias/apagar", { arquivo_ids: ids });
      if (!plano.arquivos) { avisar(plano.recusadas ? "Não dá: seria a última cópia (ou a que fica não está acessível agora)." : "Nada para apagar."); return; }
      confirmar(titulo, plano, extra, () => post("/api/copias/apagar", { arquivo_ids: ids, confirmar: true }));
    } catch (e) { avisar(e.message); }
  }
  function confirmar(titulo, plano, extra, fazer) {
    let texto = `${numero(plano.arquivos)} arquivo(s), ${tamanho(plano.bytes)}, vão para a Lixeira do Windows (dá para recuperar por lá).`;
    if (plano.por_hd.length) texto += `\n\nSaem de: ${plano.por_hd.map((x) => `${x.hd} (${numero(x.arquivos)})`).join(", ")}.`;
    if (plano.recusadas) texto += `\n\n${numero(plano.recusadas)} ficam: seriam a última cópia, ou a cópia que fica não está acessível agora.`;
    texto += extra + "\n\nA foto continua no app, pela cópia que fica.";
    app.dialogo = {
      tipo: "confirmar", titulo, texto, botao: "Mandar para a Lixeira", perigo: true,
      aoConfirmar: async () => {
        const r = await fazer();
        avisar(`${numero(r.apagadas)} cópia(s) na Lixeira do Windows${r.falhas && r.falhas.length ? ` · ${r.falhas.length} com erro` : ""}`, { ms: 6000 });
        dadosMudaram(); carregar();
      },
    };
  }
  function apagarGrupo(g) {
    const sai = doGrupo(g);
    const ficam = g.arquivos.filter((a) => !marcadas[a.id]);
    const hdsQueSaem = new Set(sai.map((a) => a.unidade_id)), hdsQueFicam = new Set(ficam.map((a) => a.unidade_id));
    const perdeBackup = [...hdsQueSaem].some((u) => !hdsQueFicam.has(u));
    apagar(sai.map((a) => a.id), "Apagar as cópias marcadas?",
      perdeBackup ? "\n\nAtenção: isto tira a cópia de um HD inteiro. Essa cópia era um backup desta foto." : "");
  }
  async function limparTudo() {
    try {
      const plano = await post("/api/copias/limpar-mesmo-hd", {});
      if (!plano.arquivos) { avisar("Nada para limpar."); return; }
      confirmar("Limpar todas as cópias no mesmo HD?", plano,
        "\n\nEm cada HD fica uma cópia de cada foto (a que não parece cópia: sem “(1)”, “- Cópia”…). Cópias em outros HDs não são tocadas: são o seu backup.",
        () => post("/api/copias/limpar-mesmo-hd", { confirmar: true }));
    } catch (e) { avisar(e.message); }
  }
  const pastaDe = (c) => c.caminho_relativo.includes("/") ? c.caminho_relativo.slice(0, c.caminho_relativo.lastIndexOf("/")) : "(raiz)";
  const nomeDe = (c) => c.caminho_relativo.split("/").pop();
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div class="linha-topo">
    <div style="display:flex;align-items:center;gap:8px">
      <button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button>
      <h1 style="margin:0">Cópias repetidas</h1>
    </div>
    {#if resumo && resumo.mesmo_hd.grupos}
      <button class="btn perigo-cheio" onclick={limparTudo}><Icone nome="limpeza" tamanho={18} />Limpar todas no mesmo HD · {tamanho(resumo.mesmo_hd.bytes)}</button>
    {/if}
  </div>
  <p class="sub" style="margin-top:8px">A mesma foto (conteúdo idêntico) guardada em mais de um lugar. As que você marcar vão para a <b>Lixeira do Windows</b>, sempre com confirmação. O app nunca apaga a última cópia.</p>
  <div class="abas" style="padding:0 0 16px">
    <button class:ativa={tipo === "mesmo_hd"} onclick={() => (tipo = "mesmo_hd")}>No mesmo HD{resumo ? ` (${numero(resumo.mesmo_hd.grupos)})` : ""}</button>
    <button class:ativa={tipo === "hds_diferentes"} onclick={() => (tipo = "hds_diferentes")}>Em HDs diferentes{resumo ? ` (${numero(resumo.hds_diferentes.grupos)})` : ""}</button>
  </div>
  {#if tipo === "hds_diferentes"}
    <div class="aviso-faixa" style="margin-bottom:16px"><Icone nome="backup" tamanho={16} /> Estas cópias estão em HDs diferentes: são <b>backup</b>. Se um HD queimar, a foto continua no outro. O normal é manter.</div>
  {/if}
  {#if !carregando && !grupos.length}
    <div class="vazio-linha" style="margin-top:8vh"><h2>Nenhuma cópia aqui</h2><p>{tipo === "mesmo_hd" ? "Nenhuma foto está repetida dentro do mesmo HD." : "Nenhuma foto tem cópia em outro HD."}</p></div>
  {/if}
  <div class="grupos-copias">
    {#each grupos as g (g.id)}
      <div class="grupo-copia">
        <div class="mini-copia" style="background-image:url({miniatura(g.id)})"></div>
        <div class="dados-copia">
          <div class="titulo-copia">{g.nome_original || "Sem nome"} <span class="meta">· {tamanho(g.tamanho)} · {g.copias} cópias{g.hds > 1 ? ` em ${g.hds} HDs` : " no mesmo HD"}</span></div>
          {#each g.arquivos as a (a.id)}
            <div class="linha-copia" class:sai={marcadas[a.id]}>
              <label><input type="checkbox" bind:checked={marcadas[a.id]} disabled={!a.conectada} />
                <span class="etiq {marcadas[a.id] ? 'erro' : 'ok'}">{marcadas[a.id] ? "apagar" : "fica"}</span></label>
              <span class="hd-copia">{a.unidade}{a.conectada ? "" : " (desconectado)"}</span>
              <span class="caminho-copia" title={a.caminho}>{pastaDe(a)} / <b>{nomeDe(a)}</b></span>
              <button class="btn sec pequeno" onclick={() => manterSo(g, a)}>Manter só esta</button>
            </div>
          {/each}
          <div class="acoes" style="margin-top:6px">
            <button class="btn perigo" disabled={!doGrupo(g).length || doGrupo(g).length === g.arquivos.length} onclick={() => apagarGrupo(g)}>
              <Icone nome="lixeira" tamanho={18} />Apagar as marcadas ({doGrupo(g).length})</button>
          </div>
        </div>
      </div>
    {/each}
  </div>
  {#if grupos.length < total}
    <div style="text-align:center;margin:20px"><button class="btn sec" disabled={carregando} onclick={() => carregar(true)}>Mostrar mais ({numero(total - grupos.length)})</button></div>
  {/if}
</div>
