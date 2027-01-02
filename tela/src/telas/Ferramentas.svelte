<script>
  // Ferramentas: arrumar a coleção (cópias repetidas, backup, limpeza).
  import Icone from "../componentes/Icone.svelte";
  import { api, patch, post } from "../lib/api.js";
  import { app, avisar } from "../lib/estado.svelte.js";
  import { numero, Prefs, tamanho } from "../lib/util.js";
  import { VOLUME_PADRAO } from "../lib/musica.js";

  let iguais = $state(null), segundo = $state(null);
  async function mudarSegundo(corpo) {
    try { segundo = await patch("/api/segundo-plano", corpo); } catch (e) { avisar(e.message); segundo = await api("/api/segundo-plano"); }
  }
  let copias = $state(null), backup = $state(null), limpeza = $state(null), musicas = $state(null);
  let hds = $state(null), priv = $state(null);
  $effect(() => {
    app.versaoDados;
    api("/api/privacidade").then((r) => (priv = r)).catch(() => {});
    api("/api/unidades").then((r) => (hds = r.filter((u) => u.bibliotecas))).catch(() => {});
    api("/api/iguais/resumo").then((r) => (iguais = r)).catch(() => {});
    api("/api/segundo-plano").then((r) => (segundo = r)).catch(() => {});
    api("/api/copias/resumo").then((r) => (copias = r)).catch(() => {});
    api("/api/backup/mapa").then((r) => (backup = r)).catch(() => {});
    api("/api/limpeza/resumo").then((r) => (limpeza = r)).catch(() => {});
    api("/api/musicas").then((r) => (musicas = r)).catch(() => {});
  });
  let volume = $state(Prefs.ler("slides.volume", VOLUME_PADRAO));
  async function abrirMusicas() {
    await api("/api/musicas/abrir-pasta", { method: "POST" }).catch(() => {});
    setTimeout(() => api("/api/musicas").then((r) => (musicas = r)).catch(() => {}), 4000);
  }
  const pct = (a, b) => (b ? Math.round((a / b) * 100) : 0);
  // v0.9.0: atualização pela internet
  let procurando = $state(false);
  async function procurarAtualizacao() {
    procurando = true;
    try {
      const r = await post("/api/atualizacao/procurar");
      app.atualizacao = r;
      window.dispatchEvent(new Event("atualizacao-mudou"));
      if (r.nova) avisar(`Saiu a versão ${r.nova.versao}: o aviso para atualizar está no canto de cima.`, { ms: 7000 });
      else if (r.erro) avisar(r.erro, { ms: 7000 });
      else avisar(`Você já está na versão mais nova (${r.atual}).`);
    } catch (e) { avisar(e.message); }
    procurando = false;
  }
  async function trocarAutomatico(ligado) {
    try { app.atualizacao = await post("/api/atualizacao/automatica", { ligado }); } catch (e) { avisar(e.message); }
  }
  $effect(() => { if (!app.atualizacao) api("/api/atualizacao").then((r) => (app.atualizacao = r)).catch(() => {}); });
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <h1>Ferramentas</h1>

  <section class="grupo-f">
    <h2>Suas fotos</h2>
    <div class="grade-ferramentas">
      <a class="ferramenta" href="#/arrumar">
        <div class="ic-f"><Icone nome="ia" tamanho={28} /></div>
        <div class="corpo-f"><h3>Arrumação de 5 minutos</h3><p>Umas 20 perguntas rápidas por vez. Cada resposta arruma a coleção e ensina a IA.</p></div>
      </a>
      <a class="ferramenta" href="#/copias">
        <div class="ic-f"><Icone nome="copias" tamanho={28} /></div>
        <div class="corpo-f"><h3>Cópias e quase iguais</h3><p>A mesma foto repetida, ou em tamanhos diferentes.</p>
          {#if copias && iguais}
            {#if copias.mesmo_hd.grupos || iguais.grupos}<div class="destaque-f">Dá para liberar {tamanho(copias.mesmo_hd.bytes + iguais.bytes)}: {numero(copias.mesmo_hd.arquivos_a_mais)} cópias a mais e {numero(iguais.a_mais)} quase iguais</div>
            {:else}<div class="ok-f">Nada repetido</div>{/if}
          {/if}</div>
      </a>
      <a class="ferramenta" href="#/backup">
        <div class="ic-f"><Icone nome="backup" tamanho={28} /></div>
        <div class="corpo-f"><h3>Mapa de backup</h3><p>Quais fotos só existem num HD.</p>
        {#if backup}
          {#if backup.sem_backup}
            <div class="alerta-f">{numero(backup.sem_backup)} fotos ({tamanho(backup.bytes_sem_backup)}) só em 1 HD · {pct(backup.com_backup, backup.total)}% têm backup</div>
          {:else if backup.total}<div class="ok-f">Todas as fotos têm cópia em outro HD</div>{/if}
        {/if}
</div>
      </a>
      <a class="ferramenta" href="#/datas">
        <div class="ic-f"><Icone nome="datas" tamanho={28} /></div>
        <div class="corpo-f"><h3>Revisar datas</h3><p>Fotos sem data confiável.</p>{#if app.revisar}<div class="destaque-f">{numero(app.revisar)} para revisar</div>{/if}</div>
      </a>
      <a class="ferramenta" href="#/privacidade">
        <div class="ic-f"><Icone nome="verificar" tamanho={28} /></div>
        <div class="corpo-f"><h3>Privacidade</h3><p>Fotos íntimas fora do Início e das histórias.</p>{#if priv && priv.situacao === "pronta"}{#if priv.conferir}<div class="destaque-f">{numero(priv.conferir)} para conferir</div>{:else}<div class="ok-f">Tudo conferido</div>{/if}{/if}</div>
      </a>
      <a class="ferramenta" href="#/limpeza">
        <div class="ic-f"><Icone nome="limpeza" tamanho={28} /></div>
        <div class="corpo-f"><h3>Limpeza e cache</h3><p>O que sobrou no app e dá para tirar.</p>
          {#if limpeza}
            {@const n = limpeza.orfas.midias + limpeza.sumidas.midias}
            {#if n || limpeza.cache.sobras}<div class="destaque-f">{numero(n)} itens fora do app{limpeza.cache.sobras ? ` · ${tamanho(limpeza.cache.bytes_sobras)} de miniaturas que sobraram` : ""}</div>
            {:else}<div class="ok-f">Nada para limpar</div>{/if}
          {/if}</div>
      </a>
    </div>
  </section>

  <section class="grupo-f">
    <h2>De onde elas vêm</h2>
    <div class="grade-ferramentas">
      <a class="ferramenta" href="#/bibliotecas">
        <div class="ic-f"><Icone nome="hd" tamanho={28} /></div>
        <div class="corpo-f"><h3>Meus HDs</h3><p>Os discos e pastas que o app lê.</p>{#if hds}<div class={hds.length ? "ok-f" : "alerta-f"}>{hds.length ? `${hds.length} ${hds.length === 1 ? "HD" : "HDs"} no álbum` : "Nenhum HD no álbum ainda"}</div>{/if}</div>
      </a>
      <a class="ferramenta" href="#/celular">
        <div class="ic-f"><Icone nome="celular" tamanho={28} /></div>
        <div class="corpo-f"><h3>Importar do celular</h3><p>iPhone ou Android, pelo cabo USB.</p></div>
      </a>
      <a class="ferramenta" href="#/recepcao">
        <div class="ic-f"><Icone nome="celular" tamanho={28} /></div>
        <div class="corpo-f"><h3>Receber pela internet</h3><p>Para o celular mandar fotos sem cabo. Vem desligado.</p></div>
      </a>
    </div>
  </section>

  <section class="grupo-f">
    <h2>O app</h2>
    <div class="grade-ferramentas">
      <a class="ferramenta" href="#/ia">
        <div class="ic-f"><Icone nome="ia" tamanho={28} /></div>
        <div class="corpo-f"><h3>Inteligência artificial</h3><p>Busca, pessoas e texto das fotos. Tudo no seu PC.</p></div>
      </a>
      <a class="ferramenta" href="#/desempenho">
        <div class="ic-f"><Icone nome="raio" tamanho={28} /></div>
        <div class="corpo-f"><h3>Desempenho</h3><p>Quanto do PC o app usa, e o teste de 2 minutos.</p></div>
      </a>
      {#if segundo && segundo.windows}
      <div class="ferramenta">
        <div class="ic-f"><Icone nome="ia" tamanho={28} /></div>
        <div class="corpo-f"><h3>Segundo plano</h3><p>Fechou no ×, o app continua, com o ícone perto do relógio. Para sair: botão direito no ícone.</p>
          <label class="linha-ia"><input type="checkbox" checked={segundo.ligado} onchange={(e) => mudarSegundo({ ligado: e.currentTarget.checked })} /><div>Continuar rodando ao fechar a janela</div></label>
          <label class="linha-ia" style="margin-top:8px"><input type="checkbox" checked={segundo.com_windows} onchange={(e) => mudarSegundo({ com_windows: e.currentTarget.checked })} /><div>Ligar junto com o Windows (só o ícone, sem janela)</div></label>
          {#if segundo.ligado && !segundo.icone}<div class="alerta-f">O ícone não apareceu desta vez: fechar a janela ainda desliga o app. Feche e abra o Álbum de novo.</div>{/if}
</div>
      </div>
      {/if}
      <div class="ferramenta">
        <div class="ic-f"><Icone nome="musica" tamanho={28} /></div>
        <div class="corpo-f"><h3>Música das apresentações</h3><p>Toca baixinho. Sem músicas suas, o app compõe uma suave.</p>
        {#if musicas}
          {#if musicas.musicas.length}<div class="ok-f">{musicas.musicas.length} {musicas.musicas.length === 1 ? "música sua" : "músicas suas"}</div>
          {:else}<div class="meta">Nenhuma música sua: usando a música do app</div>{/if}
        {/if}
        <label class="meta volume-ferramenta">Volume
          <input type="range" min="5" max="100" step="5" value={volume}
            oninput={(e) => { volume = +e.currentTarget.value; Prefs.gravar("slides.volume", volume); }} />
          <span>{volume === VOLUME_PADRAO ? "padrão (baixinho)" : volume}</span></label>
        <div class="acoes" style="margin-top:10px;justify-content:flex-start">
          <button class="btn" onclick={abrirMusicas}>Abrir pasta de músicas</button>
          {#if musicas && musicas.musicas.length}<button class="btn sec" onclick={() => (app.nomesMusicas = true)}><Icone nome="editar" tamanho={18} />Dar nome às músicas</button>{/if}
        </div>
</div>
      </div>
      <div class="ferramenta">
        <div class="ic-f"><Icone nome="atualizar" tamanho={28} /></div>
        <div class="corpo-f"><h3>Atualizações</h3><p>O app avisa quando sai versão nova.</p>
        {#if app.atualizacao}
          {@const at = app.atualizacao}
          {#if at.nova}<div class="destaque-f">Versão {at.nova.versao} disponível (você está na {at.atual})</div>
          {:else}<div class="ok-f">Versão {at.atual}{at.ultima_verificacao ? " · a mais nova" : ""}</div>{/if}
          <label class="meta" style="display:flex;gap:6px;align-items:center;margin-top:6px">
            <input type="checkbox" checked={at.automatico} onchange={(e) => trocarAutomatico(e.currentTarget.checked)} />
            Procurar sozinho (ao abrir e a cada 6 horas)</label>
        {/if}
        <div class="acoes" style="margin-top:10px;justify-content:flex-start">
          <button class="btn sec" disabled={procurando} onclick={procurarAtualizacao}>{procurando ? "Procurando…" : "Procurar agora"}</button>
          {#if app.atualizacao}<a class="btn sec" href={app.atualizacao.repositorio} target="_blank" rel="noopener">Ver no GitHub</a>{/if}
        </div>
</div>
      </div>
    </div>
  </section>
</div>
