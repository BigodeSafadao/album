<script>
  // Mapa de backup: o que só existe num HD (se ele queimar, perde) e o que tem cópia em outro.
  import Icone from "../componentes/Icone.svelte";
  import { onDestroy } from "svelte";
  import { api, apagar, patch, post } from "../lib/api.js";
  import { app, avisar, dadosMudaram, ir } from "../lib/estado.svelte.js";
  import { falta, numero, tamanho } from "../lib/util.js";

  let m = $state(null);
  $effect(() => { app.versaoDados; api("/api/backup/mapa").then((r) => (m = r)).catch((e) => avisar(e.message)); });
  let pct = $derived(m && m.total ? Math.round((m.com_backup / m.total) * 100) : 0);

  // ---- Backup organizado: copiar tudo para um disco escolhido, separado por tipo e ano.
  let d = $state(null);              // destinos, discos, estado
  let escolhendo = $state(false), serial = $state(null), pasta = $state("Backup Álbum");
  let plano = $state(null), carregandoPlano = $state(false);
  let estadoBkp = $state(null), timer;
  async function carregarDestinos() {
    try {
      d = await api("/api/backup/destinos");
      estadoBkp = d.estado;
      if (!serial) serial = (d.discos.find((x) => x.recomendado) || d.discos[0] || {}).serial;
      if (estadoBkp.rodando) acompanhar();
    } catch (e) { avisar(e.message); }
  }
  carregarDestinos();
  onDestroy(() => clearInterval(timer));
  const disco = (s) => d && d.discos.find((x) => x.serial === s);
  const nomeDisco = (x) => x ? `${x.nome} (${x.letra}:)` : "";
  const ordemTipos = ["Fotos", "Vídeos", "Capturas de tela", "WhatsApp", "Da internet", "Séries"];

  async function verPlano(s = serial, p = pasta) {
    carregandoPlano = true; plano = null;
    try { plano = await post("/api/backup/plano", { serial: s, pasta: p }); serial = s; pasta = p; }
    catch (e) { avisar(e.message); }
    carregandoPlano = false;
  }
  async function iniciar() {
    try {
      estadoBkp = await post("/api/backup/iniciar", { serial, pasta });
      escolhendo = false; plano = null;
      acompanhar();
    } catch (e) { avisar(e.message); }
  }
  function acompanhar() {
    clearInterval(timer);
    timer = setInterval(async () => {
      try {
        estadoBkp = await api("/api/backup/estado");
        if (!estadoBkp.rodando) {
          clearInterval(timer);
          avisar(estadoBkp.fase === "pronto" ? `Backup pronto: ${estadoBkp.mensagem}` : estadoBkp.mensagem, { ms: 7000 });
          carregarDestinos(); dadosMudaram();
        }
      } catch (e) { clearInterval(timer); }
    }, 1000);
  }
  async function pausar() { await post("/api/backup/cancelar"); }
  async function verificar(dest) {
    try { estadoBkp = await post("/api/backup/verificar", { backup_id: dest.id }); acompanhar(); }
    catch (e) { avisar(e.message); }
  }
  async function mudarAutomatico(dest, ligado) {
    try {
      await patch(`/api/backup/destinos/${dest.id}`, { automatico: ligado });
      dest.automatico = ligado ? 1 : 0;
      avisar(ligado ? "Backup automático ligado: quando este disco for conectado, o app copia o que for novo."
                    : "Backup automático desligado para este disco.", { ms: 5000 });
    } catch (e) { avisar(e.message); }
  }
  const fasesTexto = { conferindo: "Conferindo o que já tem backup…", verificando: "Relendo as cópias para ver se estão perfeitas…" };
  function esquecer(dest) {
    app.dialogo = {
      tipo: "confirmar", titulo: "Esquecer este backup?", botao: "Esquecer", perigo: true,
      texto: `O app deixa de contar as cópias em ${dest.unidade}\\${dest.caminho_relativo} como backup. NADA é apagado: os arquivos continuam no disco.`,
      aoConfirmar: async () => { await apagar(`/api/backup/destinos/${dest.id}`); carregarDestinos(); dadosMudaram(); },
    };
  }
  const quando = (t) => t ? new Date(t).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "";
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <div style="display:flex;align-items:center;gap:8px">
    <button class="icone" title="Voltar para Ferramentas" onclick={() => ir("ferramentas")}><Icone nome="voltar" /></button>
    <h1 style="margin:0">Mapa de backup</h1>
  </div>
  <p class="sub" style="margin-top:8px">Uma foto está protegida quando existe em <b>dois HDs diferentes</b>. Duas cópias no mesmo HD não protegem: se ele queimar, as duas se vão.</p>
  <!-- Backup organizado -->
  <div class="cartao backup-org">
    <h3><Icone nome="backup" tamanho={20} />Backup organizado</h3>
    <p class="meta">Copia tudo para outro disco, numa pasta separada por tipo e ano: <b>Fotos</b>, <b>Vídeos</b>,
      <b>Capturas de tela</b>, <b>WhatsApp</b>, <b>Da internet</b> e <b>Séries</b>. Só acrescenta (nunca apaga nem
      substitui), confere cada cópia, e da próxima vez copia só o que é novo. Lixeira e pasta trancada ficam de fora.</p>

    {#if estadoBkp && estadoBkp.rodando}
      {@const p = estadoBkp.bytes_total ? (estadoBkp.bytes_feitos / estadoBkp.bytes_total) * 100 : 0}
      <div class="progresso-backup">
        <div class="meta"><b style="color:var(--texto)">{fasesTexto[estadoBkp.fase] || "Copiando…"}</b>
          {numero(estadoBkp.feitos)} de {numero(estadoBkp.total)} · {tamanho(estadoBkp.bytes_feitos)} de {tamanho(estadoBkp.bytes_total)}
          {#if estadoBkp.restante != null} · falta ~{falta(estadoBkp.restante)}{/if}</div>
        <div class="progresso"><div style="width:{p.toFixed(1)}%"></div></div>
        <div class="meta atual-backup" title={estadoBkp.atual}>{estadoBkp.atual}</div>
        <div class="acoes"><button class="btn sec" onclick={pausar}>Pausar</button></div>
      </div>
    {:else if d}
      {#each d.destinos as dest (dest.id)}
        <div class="destino-backup">
          <div>
            <div><b>{dest.unidade}{dest.conectado && dest.ultima_letra ? ` (${dest.ultima_letra}:)` : ""}</b> › {dest.caminho_relativo}
              <span class="etiq {dest.conectado ? 'ok' : 'off'}">{dest.conectado ? "conectado" : "desconectado"}</span></div>
            <div class="meta">{numero(dest.copias)} cópias{dest.ultimo_em ? ` · último backup em ${quando(dest.ultimo_em)}` : ""}
              {#if dest.ultimo_resumo && dest.ultimo_resumo.erros} · <span class="erro">{dest.ultimo_resumo.erros} com problema</span>{/if}</div>
            {#each [dest.ultima_verificacao_resumo] as v}<div class="meta">
              {#if v}
                Verificado em {quando(dest.ultima_verificacao)}:
                {#if v.quantas_estragadas || v.quantas_sumidas}
                  <span class="erro">{v.quantas_estragadas ? `${numero(v.quantas_estragadas)} estragada(s)` : ""}{v.quantas_estragadas && v.quantas_sumidas ? " e " : ""}{v.quantas_sumidas ? `${numero(v.quantas_sumidas)} sumida(s)` : ""}</span>
                  — o próximo backup refaz essas cópias
                {:else}<span style="color:var(--ok)">{numero(v.boas)} cópias perfeitas</span>{v.todas ? "" : " (parte das cópias; o resto na próxima)"}{/if}
              {:else}Cópias ainda não verificadas{/if}
            </div>{/each}
            <label class="meta auto-backup" title="Quando este disco for conectado, o app copia sozinho o que for novo (e confere um pouco das cópias antigas).">
              <input type="checkbox" checked={!!dest.automatico} onchange={(e) => mudarAutomatico(dest, e.currentTarget.checked)} />
              Backup automático quando este disco for conectado</label>
          </div>
          <span class="espaco"></span>
          {#if dest.conectado}
            <button class="btn sec" title="Relê todas as cópias e compara com o original, para achar arquivos estragados no disco" onclick={() => verificar(dest)}>
              <Icone nome="verificar" tamanho={18} />Verificar cópias</button>
            <button class="btn" onclick={() => { escolhendo = true; verPlano(dest.serial, dest.caminho_relativo); }}>Atualizar backup</button>
          {/if}
          <button class="icone" title="Esquecer este backup (nada é apagado)" onclick={() => esquecer(dest)}><Icone nome="fechar" /></button>
        </div>
      {/each}
      {#if estadoBkp && !estadoBkp.rodando && estadoBkp.mensagem && estadoBkp.fase !== "parado"}
        <div class="meta" class:erro={estadoBkp.fase === "erro"} style="margin:6px 0">{estadoBkp.mensagem}</div>
        {#if estadoBkp.erros && estadoBkp.erros.length}
          <details class="meta"><summary>{estadoBkp.quantos_erros} arquivo(s) não copiados</summary>
            {#each estadoBkp.erros as er}<div>{er.arquivo}: {er.erro}</div>{/each}</details>
        {/if}
      {/if}

      {#if !escolhendo}
        <div class="acoes"><button class="btn {d.destinos.length ? 'sec' : ''}" onclick={() => { escolhendo = true; plano = null; }}>
          {d.destinos.length ? "Fazer backup em outro disco" : "Escolher o disco do backup"}</button></div>
      {:else}
        <div class="escolha-disco">
          <div class="meta" style="margin-bottom:6px">Escolha o disco (de preferência um que <b>não</b> tenha as suas fotos):</div>
          {#each d.discos as x (x.serial)}
            <label class="opcao-disco" class:marcado={serial === x.serial}>
              <input type="radio" name="disco" value={x.serial} checked={serial === x.serial} onchange={() => { serial = x.serial; plano = null; }} />
              <Icone nome="hd" tamanho={20} />
              <div>
                <div><b>{nomeDisco(x)}</b> {#if x.recomendado}<span class="etiq ok">recomendado</span>{/if}</div>
                <div class="meta">{x.livre != null ? tamanho(x.livre) + " livres" : ""}{x.total ? " de " + tamanho(x.total) : ""}
                  · {x.originais ? `${numero(x.originais)} fotos suas estão neste disco (essas não vão para o backup dele)` : "nenhuma foto sua está aqui"}</div>
              </div>
            </label>
          {/each}
          <label class="meta nome-pasta-backup">Nome da pasta: <input bind:value={pasta} maxlength="80" oninput={() => (plano = null)} /></label>
          <div class="acoes">
            <button class="btn sec" onclick={() => { escolhendo = false; plano = null; }}>Cancelar</button>
            <button class="btn" disabled={!serial || carregandoPlano} onclick={() => verPlano()}>{carregandoPlano ? "Calculando…" : "Ver o que será copiado"}</button>
          </div>
          {#if plano}
            <div class="plano-backup">
              <div class="meta">Destino: <b style="color:var(--texto)">{plano.destino}</b></div>
              {#if plano.a_copiar}
                <div class="tipos-backup">
                  {#each plano.por_categoria as c}<div><span>📁 {c.categoria}</span><span>{numero(c.arquivos)} · {tamanho(c.bytes)}</span></div>{/each}
                </div>
                <div class="meta"><b style="color:var(--texto)">{numero(plano.a_copiar)} arquivos ({tamanho(plano.bytes_a_copiar)}) para copiar</b>
                  {#if plano.ja_no_backup} · {numero(plano.ja_no_backup)} já têm backup aqui{/if}</div>
              {:else}
                <div class="ok-f">Nada novo para copiar{plano.ja_no_backup ? `: ${numero(plano.ja_no_backup)} já têm backup aqui` : ""}.</div>
              {/if}
              {#if plano.no_mesmo_disco}<div class="meta alerta-f">{numero(plano.no_mesmo_disco)} ficam de fora porque o original já está neste disco (para protegê-las, faça backup delas em outro disco).</div>{/if}
              {#if plano.origem_desconectada}<div class="meta">{numero(plano.origem_desconectada)} estão em HD desconectado: entram na próxima vez.</div>{/if}
              {#if !plano.cabe}<div class="meta erro">Não cabe: o disco tem {tamanho(plano.livre)} livres.</div>{/if}
              {#if plano.a_copiar && plano.cabe}<div class="acoes"><button class="btn" onclick={iniciar}><Icone nome="backup" tamanho={18} />Fazer backup agora</button></div>{/if}
            </div>
          {/if}
        </div>
      {/if}
    {/if}
  </div>

  {#if m}
    <div class="cartao resumo-backup">
      <div class="rosca" style="--p:{pct}"><span>{pct}%</span></div>
      <div>
        <h3>{pct}% das suas fotos e vídeos têm backup</h3>
        <div class="meta">{numero(m.com_backup)} em 2 ou mais HDs · <b class:erro={m.sem_backup}>{numero(m.sem_backup)} só em 1 HD ({tamanho(m.bytes_sem_backup)})</b></div>
        {#if m.copias_no_mesmo_hd}<div class="meta">{numero(m.copias_no_mesmo_hd)} têm cópia, mas no mesmo HD (não conta como backup).</div>{/if}
        {#if m.sem_backup}
          <div class="meta" style="margin-top:6px">Para proteger: use o <b>Backup organizado</b> acima, escolhendo um disco diferente de onde as fotos estão.</div>
        {/if}
      </div>
    </div>
    <h2>Por HD</h2>
    <div class="cartoes">
      {#each m.hds as hd (hd.id)}
        <div class="cartao">
          <h3><Icone nome="hd" tamanho={18} />{hd.nome}{hd.letra && hd.conectada ? ` (${hd.letra}:)` : ""}
            <span class="etiq {hd.conectada ? 'ok' : 'off'}">{hd.conectada ? "conectado" : "desconectado"}</span></h3>
          <div class="meta">{numero(hd.total)} fotos e vídeos · {tamanho(hd.bytes)}</div>
          <div class="barra-backup"><div style="width:{hd.total ? (hd.so_aqui / hd.total) * 100 : 0}%"></div></div>
          <div class="meta"><b class:erro={hd.so_aqui}>{numero(hd.so_aqui)} só existem aqui</b> ({tamanho(hd.bytes_so_aqui)}) · {numero(hd.total - hd.so_aqui)} têm cópia em outro HD</div>
          {#if hd.pastas.length}
            <div class="pastas-backup">
              {#each hd.pastas as p}<div><span title={p.pasta}>📁 {p.pasta}</span><span>{numero(p.fotos)} · {tamanho(p.bytes)}</span></div>{/each}
            </div>
          {/if}
          {#if hd.so_aqui}<div class="acoes"><a class="btn sec" href="#/sembackup/{hd.id}">Ver as que só estão aqui</a></div>{/if}
        </div>
      {/each}
    </div>
  {/if}
</div>
