<script>
  // Ferramentas: arrumar a coleção (cópias repetidas, backup, limpeza).
  import Icone from "../componentes/Icone.svelte";
  import { api, patch, post } from "../lib/api.js";
  import { limparPrevia, tamanhoPrevia } from "../lib/cache.js";
  import { app, avisar, dadosMudaram } from "../lib/estado.svelte.js";
  import { numero, Prefs, tamanho } from "../lib/util.js";
  import { VOLUME_PADRAO } from "../lib/musica.js";

  let iguais = $state(null), segundo = $state(null);
  async function mudarSegundo(corpo) {
    try { segundo = await patch("/api/segundo-plano", corpo); } catch (e) { avisar(e.message); segundo = await api("/api/segundo-plano"); }
  }
  let copias = $state(null), backup = $state(null), limpeza = $state(null), musicas = $state(null);
  let cache = $state(null), previaTela = $state(0), limpandoCache = $state(false);
  let refazerMini = $state(false), apagarVideos = $state(false), ocupadoCache = $state(false);
  $effect(() => {
    app.versaoDados;
    api("/api/cache").then((r) => (cache = r)).catch(() => {});
    tamanhoPrevia().then((n) => (previaTela = n));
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
  async function limparCache() {
    ocupadoCache = true;
    try {
      const r = await post("/api/cache/limpar", { refazer_miniaturas: refazerMini, apagar_videos: apagarVideos });
      await limparPrevia();
      limpandoCache = false;
      avisar(`Cache limpo: ${tamanho(r.bytes)} liberados` + (r.refazer_miniaturas ? ` · refazendo ${numero(r.refazer_miniaturas)} miniaturas aos poucos` : ""), { ms: 7000 });
      dadosMudaram();
    } catch (e) { avisar(e.message); }
    ocupadoCache = false;
  }
</script>

<div class="tela-pagina" style="position:absolute;inset:0">
  <h1>Ferramentas</h1>
  <p class="sub">Para deixar a coleção arrumada e segura.</p>
  <div class="grade-ferramentas">
    <a class="ferramenta" href="#/copias">
      <div class="ic-f"><Icone nome="copias" tamanho={28} /></div>
      <div class="corpo-f">
        <h3>Cópias repetidas</h3>
        <p>A mesma foto guardada em mais de um lugar.</p>
        {#if copias}
          {#if copias.mesmo_hd.grupos}
            <div class="destaque-f">{numero(copias.mesmo_hd.arquivos_a_mais)} {copias.mesmo_hd.arquivos_a_mais === 1 ? "cópia" : "cópias"} a mais no mesmo HD · dá para liberar {tamanho(copias.mesmo_hd.bytes)}</div>
          {:else}<div class="ok-f">Nenhuma cópia desnecessária no mesmo HD</div>{/if}
          {#if copias.hds_diferentes.grupos}<div class="meta">{numero(copias.hds_diferentes.grupos)} fotos com cópia em outro HD (isso é backup: bom!)</div>{/if}
        {/if}
      </div>
    </a>
    <a class="ferramenta" href="#/iguais">
      <div class="ic-f"><Icone nome="parecidas" tamanho={28} /></div>
      <div class="corpo-f">
        <h3>Fotos quase iguais</h3>
        <p>A mesma foto em tamanhos diferentes: a original e a do WhatsApp, por exemplo.</p>
        {#if iguais}
          {#if iguais.grupos}<div class="destaque-f">{numero(iguais.a_mais)} {iguais.a_mais === 1 ? "foto menor" : "fotos menores"} que dá para tirar · {tamanho(iguais.bytes)}</div>
          {:else}<div class="ok-f">Nenhuma encontrada até agora</div>{/if}
        {/if}
      </div>
    </a>
    {#if segundo && segundo.windows}
      <div class="ferramenta">
        <div class="ic-f"><Icone nome="ia" tamanho={28} /></div>
        <div class="corpo-f">
          <h3>Segundo plano</h3>
          <p>Ao fechar a janela no ×, o app continua trabalhando, com o ícone perto do relógio. Para fechar de verdade: botão direito no ícone → Sair.</p>
          <label class="linha-ia"><input type="checkbox" checked={segundo.ligado} onchange={(e) => mudarSegundo({ ligado: e.currentTarget.checked })} /><div>Continuar rodando ao fechar a janela</div></label>
          <label class="linha-ia" style="margin-top:8px"><input type="checkbox" checked={segundo.com_windows} onchange={(e) => mudarSegundo({ com_windows: e.currentTarget.checked })} /><div>Ligar junto com o Windows (só o ícone, sem janela)</div></label>
          {#if segundo.ligado && !segundo.icone}<div class="alerta-f">O ícone não apareceu desta vez: fechar a janela ainda desliga o app. Feche e abra o Álbum de novo.</div>{/if}
        </div>
      </div>
    {/if}
    <a class="ferramenta" href="#/backup">
      <div class="ic-f"><Icone nome="backup" tamanho={28} /></div>
      <div class="corpo-f">
        <h3>Mapa de backup</h3>
        <p>Quais fotos só existem num HD (se ele queimar, elas se perdem) e o backup organizado em outro disco.</p>
        {#if backup}
          {#if backup.sem_backup}
            <div class="alerta-f">{numero(backup.sem_backup)} fotos ({tamanho(backup.bytes_sem_backup)}) só em 1 HD · {pct(backup.com_backup, backup.total)}% têm backup</div>
          {:else if backup.total}<div class="ok-f">Todas as fotos têm cópia em outro HD</div>{/if}
        {/if}
      </div>
    </a>
    <a class="ferramenta" href="#/limpeza">
      <div class="ic-f"><Icone nome="limpeza" tamanho={28} /></div>
      <div class="corpo-f">
        <h3>Limpeza</h3>
        <p>Fotos de pastas que você tirou do app, arquivos que sumiram do HD e miniaturas que sobraram.</p>
        {#if limpeza}
          {@const n = limpeza.orfas.midias + limpeza.sumidas.midias}
          {#if n || limpeza.cache.sobras}
            <div class="destaque-f">{numero(n)} itens fora do app{limpeza.cache.sobras ? ` · ${tamanho(limpeza.cache.bytes_sobras)} de miniaturas que sobraram` : ""}</div>
          {:else}<div class="ok-f">Nada para limpar</div>{/if}
          <div class="meta">Miniaturas e prévias ocupam {tamanho(limpeza.cache.bytes)} no disco do Windows</div>
        {/if}
      </div>
    </a>
    <div class="ferramenta">
      <div class="ic-f"><Icone nome="raio" tamanho={28} /></div>
      <div class="corpo-f">
        <h3>Cache do app</h3>
        <p>O que o app guarda para abrir e rolar rápido: miniaturas, prévias, a prévia da tela e a memória dos HDs
          (se um HD ou pasta sair do álbum e voltar, entra na hora). Continua guardado mesmo com o HD desligado.</p>
        {#if cache}
          <div class="ok-f">{tamanho(cache.bytes + previaTela)} guardados</div>
          <div class="meta">Miniaturas e prévias {tamanho(cache.partes.miniaturas + cache.partes.previas)}
            {#if cache.partes.videos} · vídeos convertidos {tamanho(cache.partes.videos)}{/if}
            {#if cache.partes.rostos} · rostos {tamanho(cache.partes.rostos)}{/if}
            · prévia da tela {tamanho(previaTela)}
            {#if cache.memoria.arquivos} · memória de {numero(cache.memoria.arquivos)} arquivos fora do álbum ({cache.memoria.hds} {cache.memoria.hds === 1 ? "HD" : "HDs"}){/if}</div>
        {/if}
        <div class="acoes" style="margin-top:10px;justify-content:flex-start">
          <button class="btn sec" onclick={() => { refazerMini = false; apagarVideos = false; limpandoCache = true; }}>Limpar o cache</button>
        </div>
      </div>
    </div>
    <div class="ferramenta">
      <div class="ic-f"><Icone nome="atualizar" tamanho={28} /></div>
      <div class="corpo-f">
        <h3>Atualizações</h3>
        <p>O app procura sozinho as versões novas no GitHub e avisa. Um clique atualiza e reabre já na versão nova;
          fotos, banco e configurações não são mexidos.</p>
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
    <a class="ferramenta" href="#/trancada">
      <div class="ic-f"><Icone nome="cadeado" tamanho={28} /></div>
      <div class="corpo-f"><h3>Pasta trancada</h3><p>Fotos que só aparecem com senha.</p></div>
    </a>
    <div class="ferramenta">
      <div class="ic-f"><Icone nome="musica" tamanho={28} /></div>
      <div class="corpo-f">
        <h3>Música das apresentações</h3>
        <p>Toca baixinho, como som ambiente, nos momentos e apresentações. Suas músicas (MP3, M4A, OGG, WAV ou FLAC
          na pasta de músicas) tocam em ordem aleatória; sem nenhuma, o app compõe uma música instrumental suave.</p>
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
    <a class="ferramenta" href="#/ia">
      <div class="ic-f"><Icone nome="ia" tamanho={28} /></div>
      <div class="corpo-f"><h3>Inteligência artificial</h3>
        <p>Busca por texto ("praia", "bolo", "cachorro") e fotos parecidas. Roda no seu PC: nenhuma foto sai do computador.</p></div>
    </a>
    <a class="ferramenta" href="#/desempenho">
      <div class="ic-f"><Icone nome="raio" tamanho={28} /></div>
      <div class="corpo-f"><h3>Desempenho</h3>
        <p>Quanto do PC o app usa (automático, leve, médio ou força total) e o teste de 2 minutos.</p></div>
    </a>
    <a class="ferramenta" href="#/celular">
      <div class="ic-f"><Icone nome="celular" tamanho={28} /></div>
      <div class="corpo-f"><h3>Importar do celular</h3>
        <p>Traz as fotos e vídeos do iPhone ou do Android pelo cabo USB. Só copia o que é novo e nada é apagado do celular.</p></div>
    </a>
    <a class="ferramenta" href="#/recepcao">
      <div class="ic-f"><Icone nome="celular" tamanho={28} /></div>
      <div class="corpo-f"><h3>Receber pela internet</h3>
        <p>A base para o celular mandar as fotos sem cabo, de casa ou da rua. Vem desligada.</p></div>
    </a>
    <a class="ferramenta" href="#/datas">
      <div class="ic-f"><Icone nome="datas" tamanho={28} /></div>
      <div class="corpo-f"><h3>Revisar datas</h3><p>Fotos sem data confiável.</p>
        {#if app.revisar}<div class="destaque-f">{numero(app.revisar)} para revisar</div>{/if}</div>
    </a>
  </div>
{#if limpandoCache}
  <div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget && !ocupadoCache) limpandoCache = false; }}>
    <div class="modal" style="width:min(560px,94vw)" role="dialog" aria-modal="true">
      <div class="m-cab"><h3>Limpar o cache</h3>
        <div class="caminho" style="word-break:normal">Use se o app estiver travando ou mostrando miniaturas erradas. Nenhuma foto, álbum, nome ou
          leitura da IA é apagado — só o que o app consegue refazer sozinho.</div></div>
      <div style="padding:4px 24px 8px;display:grid;gap:12px">
        <div class="meta">Sempre: miniaturas que sobraram, recortes de rostos, a prévia da tela e o que o navegador do app guardou.</div>
        <label class="linha-ia"><input type="checkbox" bind:checked={refazerMini} />
          <div>Refazer as miniaturas e prévias<div class="meta">Das fotos dos HDs ligados agora (o app refaz aos poucos, em segundo plano).
            As dos HDs desligados ficam, senão essas fotos ficariam sem imagem.</div></div></label>
        <label class="linha-ia"><input type="checkbox" bind:checked={apagarVideos} />
          <div>Apagar também os vídeos convertidos<div class="meta">Refazer pode levar horas. Só se algum vídeo estiver com problema.</div></div></label>
      </div>
      <div class="m-rodape">
        <button class="btn sec" disabled={ocupadoCache} onclick={() => (limpandoCache = false)}>Cancelar</button>
        <button class="btn perigo" disabled={ocupadoCache} onclick={limparCache}>{ocupadoCache ? "Limpando…" : "Limpar"}</button>
      </div>
    </div>
  </div>
{/if}
</div>
