// O player de todos os vídeos do app. Ele toca de três jeitos:
//   direto — o navegador entende o arquivo; o app lê tudo do HD para a memória (até 100%);
//   hls    — o app prepara o vídeo em pedaços, na velocidade máxima (até 100%), e dá para pular na hora;
//   vivo   — sem espaço no disco para guardar os pedaços: prepara só um pouco à frente (o jeito antigo).
// O app prepara o vídeo "ao vivo", a partir do ponto que você escolhe: por isso a barra de tempo
// é nossa (o navegador não sabe a duração de um vídeo que ainda está sendo preparado).
import { api, post } from "./api.js";
import { svg } from "./icones.js";
import { fundoDoVideo, lugarDaImagem, melhorarImagem } from "./melhorar.js";
import { duracao, Prefs } from "./util.js";

let hevcNaoToca = false;          // a 1ª vez que o HEVC falhar, os próximos já vão convertidos

function suportaHevc(bits) {
  const codec = bits === 10 ? 'video/mp4; codecs="hvc1.2.4.L153.B0"' : 'video/mp4; codecs="hvc1.1.6.L153.B0"';
  try {
    if (window.MediaSource && MediaSource.isTypeSupported(codec)) return true;
    return document.createElement("video").canPlayType(codec) === "probably";
  } catch (e) { return false; }
}

const segs = (t) => {
  const p = t.split(":").map(Number);
  return p.length === 3 ? p[0] * 3600 + p[1] * 60 + p[2] : p[0] * 60 + p[1];
};
const ENTIDADES = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&nbsp;": " ", "&quot;": '"', "&#39;": "'" };

export function lerVtt(texto) {
  const cues = [];
  for (const bloco of texto.replace(/\r/g, "").split(/\n{2,}/)) {
    const linhas = bloco.split("\n");
    const i = linhas.findIndex((l) => l.includes("-->"));
    if (i < 0) continue;
    const [a, b] = linhas[i].split("-->").map((x) => segs(x.trim().split(/\s+/)[0]));
    const txt = linhas.slice(i + 1).join("\n").replace(/<[^>]+>/g, "").replace(/\{\\[^}]*\}/g, "")
      .replace(/&[#a-z0-9]+;/gi, (e) => ENTIDADES[e] || e).trim();
    if (txt && b > a) cues.push({ a, b, txt });
  }
  return cues.sort((x, y) => x.a - y.a);
}

const tempo = (s) => duracao(Math.max(0, s) * 1000);

// caixa: onde o player entra. op: { poster, seguinte (texto do botão "próximo", ou null), aoSeguinte(),
// aoTerminar(), aoErro(mensagem), avisar(texto, opcoes) }
export async function criarPlayer(caixa, id, op = {}) {
  const f = await api(`/api/midias/${id}/faixas`);
  const D = f.duracao || 0;
  const hevcOk = () => !hevcNaoToca && suportaHevc(f.video.bits);
  let jeito = f.direto && (f.copiar !== "hevc" || !f.direto.endsWith("/original") || hevcOk()) ? "direto" : "hls";
  let Hls = null, hls = null, sessao = null, trecho = null, carga = null, pedido = 0, relogioCarga = 0, trocando = false;
  let modo = f.copiar === "h264" || (f.copiar === "hevc" && !hevcNaoToca && suportaHevc(f.video.bits)) ? "copiar" : "converter";
  let audio = f.audio_padrao;
  let legenda = Prefs.ler("legendas", true) ? f.legenda_padrao : null;
  let offset = 0, cues = [], destruido = false, arrastando = null, animacao = 0, ultimoSalvo = 0, preenchendo = false;

  const el = document.createElement("div");
  el.className = "player";
  el.innerHTML = `
    <video playsinline autoplay></video>
    <div class="legenda-tela"></div>
    <div class="carregando"><div class="girando"></div><div class="txt"></div></div>
    <div class="controles">
      <div class="linha-tempo"><div class="trilho"><div class="partes"></div><div class="feito"></div></div><div class="bolinha"></div><div class="balao"></div></div>
      <div class="botoes">
        <button data-a="play" title="Tocar/pausar (Espaço)">${svg("pausa")}</button>
        <button data-a="volta" class="pular volta" title="Voltar 10 segundos (J)">${svg("pular", 28)}<span>10</span></button>
        <button data-a="avanca" class="pular" title="Avançar 10 segundos (L)">${svg("pular", 28)}<span>10</span></button>
        <button data-a="mudo" title="Som (M)">${svg("volume")}</button>
        <input class="vol" type="range" min="0" max="1" step="0.05" title="Volume" />
        <span class="vol-num" title="Volume"></span>
        <span class="tempo"></span>
        <span class="carga" title="Quanto do vídeo já está carregado"></span>
        <span class="espaco"></span>
        <button data-a="seguinte" class="seguinte" title="Próximo episódio">${svg("seguinte")}<span></span></button>
        <button data-a="preencher" title="Preencher a tela, cortando as sobras (Z)" style="display:none">${svg("cortar")}</button>
        <button data-a="melhorar" title="Melhorar a imagem: nitidez, luz e cor, na hora (Q)">${svg("varinha")}</button>
        <button data-a="audio" title="Idioma do áudio">${svg("audio")}</button>
        <button data-a="legenda" title="Legendas (C)">${svg("legenda")}</button>
        <button data-a="tela" title="Tela cheia (Enter)">${svg("telaCheia")}</button>
      </div>
    </div>
    <div class="menu-player"></div>`;
  caixa.appendChild(el);
  const $ = (s) => el.querySelector(s);
  const v = $("video"), tela = $(".legenda-tela"), carregando = $(".carregando"), menuEl = $(".menu-player");
  const feito = $(".feito"), partes = $(".partes"), textoCarga = $(".carga"), bolinha = $(".bolinha"), balao = $(".balao"), trilho = $(".linha-tempo");
  v.poster = op.poster || "";
  v.volume = Prefs.ler("volume", 1);
  v.muted = Prefs.ler("mudo", false);
  $(".vol").value = v.volume;
  // v0.9.5: número discreto ao lado da barra (0–100; "mudo" quando sem som), sempre igual ao volume de verdade.
  const mostrarVolume = () => {
    $(".vol-num").textContent = v.muted || v.volume === 0 ? "mudo" : String(Math.round(v.volume * 100));
    $(".vol").value = v.volume;
  };
  v.addEventListener("volumechange", mostrarVolume);
  mostrarVolume();
  if (!f.audios.length || f.audios.length < 2) $('[data-a="audio"]').style.display = "none";
  if (!f.legendas.some((l) => l.texto)) $('[data-a="legenda"]').style.display = "none";
  const btnSeguinte = $('[data-a="seguinte"]');
  if (op.seguinte) btnSeguinte.querySelector("span").textContent = op.seguinte; else btnSeguinte.style.display = "none";

  const agora = () => offset + (v.currentTime || 0);
  const url = (t) => `/api/midias/${id}/assistir?t=${t.toFixed(2)}&modo=${modo}${audio != null ? "&audio=" + audio : ""}`;

  // ------------------------------------------------------------------ ir para um ponto do vídeo

  async function carregar(t) {
    t = Math.min(Math.max(0, t), Math.max(0, D - 1));
    const meu = ++pedido;
    if (jeito === "direto") {
      if (!v.getAttribute("src")) {
        offset = 0;
        carregando.classList.add("ver");
        v.src = f.direto;
        if (t > 0) v.addEventListener("loadedmetadata", () => { v.currentTime = t; }, { once: true });
        post(`/api/midias/${id}/carregar`, { modo: "direto" }).then((c) => { if (!destruido && jeito === "direto") { sessao = c.chave; carga = c; vigiarCarga(); } }).catch(() => {});
      } else v.currentTime = t;
      v.play().catch(() => {});
      desenhar(t);
      return;
    }
    if (jeito === "vivo") return aoVivo(t);
    // Dentro do trecho que está tocando e já carregado: pula na hora.
    if (hls && trecho && !trocando && t >= trecho.inicio && t < offset + sabido - 0.5) { v.currentTime = t - offset; v.play().catch(() => {}); desenhar(t); return; }
    trocando = true; alvo = t;
    carregando.classList.add("ver");
    carregando.querySelector(".txt").textContent = modo === "converter" ? "Preparando o vídeo…" : "Carregando…";
    desenhar(t);
    try {
      if (!Hls) Hls = (await import("hls.js/light")).default;
      if (!Hls.isSupported()) { jeito = "vivo"; trocando = false; return aoVivo(t); }
      const s = await post(`/api/midias/${id}/carregar`, { modo, audio, t });
      if (destruido || meu !== pedido) return;
      sessao = s.chave; vigiarCarga();
      if (hls && trecho && trecho.lista === s.lista && t < offset + sabido - 0.5) { trecho = s; trocando = false; v.currentTime = Math.max(0, t - offset); v.play().catch(() => {}); return; }
      if (hls) hls.destroy();
      trecho = s; offset = s.inicio; sabido = 0;
      hls = new Hls({ startPosition: Math.max(0, t - offset), maxBufferLength: 60, maxMaxBufferLength: 120, backBufferLength: 60,
                      liveDurationInfinity: false, liveSyncDurationCount: 1, liveMaxLatencyDurationCount: Infinity, enableWorker: true });
      hls.on(Hls.Events.ERROR, (_, e) => {
        if (!e.fatal) return;
        if (e.type === Hls.ErrorTypes.MEDIA_ERROR && !hls.recuperou) { hls.recuperou = true; hls.recoverMediaError(); return; }
        falhou();
      });
      // Até onde o navegador já conhece (a lista cresce enquanto o vídeo carrega).
      hls.on(Hls.Events.LEVEL_UPDATED, (_, e) => { sabido = e.details.edge; });
      hls.on(Hls.Events.MANIFEST_PARSED, () => v.play().catch(() => {}));
      hls.loadSource(s.lista);
      hls.attachMedia(v);
      trocando = false;
    } catch (e) {
      if (destruido || meu !== pedido) return;
      trocando = false;
      if (e.status === 507) { jeito = "vivo"; op.avisar && op.avisar("Pouco espaço livre no disco: o vídeo toca, mas não carrega inteiro."); return aoVivo(t); }
      falhou();
    }
  }
  let alvo = 0, sabido = 0;

  // De segundo em segundo: quanto já carregou (e avisa o app que tem vídeo tocando, para a IA esperar).
  async function vigiarCarga() {
    clearTimeout(relogioCarga);
    if (destruido || !sessao) return;
    const chave = sessao;
    try {
      const c = await api(`/api/assistir/${chave}/estado?tocando=${!v.paused || !c_completo()}`);
      if (destruido || chave !== sessao) return;
      carga = c;
      if (trecho && c.trechos) { const t = c.trechos.find((x) => x[0] === trecho.trecho); if (t) trecho.ate = t[2]; }
      desenharCarga();
    } catch (e) {}
    relogioCarga = setTimeout(vigiarCarga, carga && carga.completo ? 8000 : 700);
  }
  const c_completo = () => !!(carga && carga.completo);

  function desenharCarga() {
    if (!carga) return;
    partes.innerHTML = carga.partes.map(([a, b]) => `<div class="buffer" style="left:${a * 100}%;width:${(carga.completo ? 1 : b) * 100 - a * 100}%"></div>`).join("");
    const pct = carga.completo ? 100 : Math.min(99, Math.floor(carga.fracao * 100));
    textoCarga.textContent = carga.erro && !carga.completo ? "" : carga.completo ? "100% carregado" : `Carregando ${pct}%`;
    textoCarga.classList.toggle("pronta", carga.completo);
  }

  function aoVivo(t) {
    offset = t; sessao = null; textoCarga.textContent = "";
    carregando.classList.add("ver");
    carregando.querySelector(".txt").textContent = modo === "converter" ? "Preparando o vídeo…" : "";
    v.src = url(t);
    v.play().catch(() => {});
    desenhar(t);
  }

  function desenhar(t = agora()) {
    const p = D ? Math.min(1, t / D) : 0;
    feito.style.width = p * 100 + "%";
    bolinha.style.left = p * 100 + "%";
    if (jeito === "vivo") {
      let fim = offset;
      try { if (v.buffered.length) fim = offset + v.buffered.end(v.buffered.length - 1); } catch (e) {}
      partes.innerHTML = `<div class="buffer" style="width:${(D ? Math.min(1, fim / D) : 0) * 100}%"></div>`;
    }
    $(".tempo").textContent = `${tempo(t)} / ${tempo(D)}`;
    if (cues.length) {
      const txt = cues.filter((c) => c.a <= t && t < c.b).map((c) => c.txt).join("\n");
      if (tela.textContent !== txt) tela.textContent = txt;
    } else if (tela.textContent) tela.textContent = "";
  }

  function laco() {
    if (destruido) return;
    if (!arrastando) desenhar(trocando ? alvo : agora());
    animacao = requestAnimationFrame(laco);
  }
  animacao = requestAnimationFrame(laco);

  async function usarLegenda(i) {
    legenda = i;
    cues = [];
    tela.textContent = "";
    Prefs.gravar("legendas", i != null);
    $('[data-a="legenda"]').classList.toggle("ligado", i != null);
    if (i == null) return;
    try {
      const r = await fetch(`/api/midias/${id}/legenda/${i}`);
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Legenda indisponível");
      if (legenda === i) cues = lerVtt(await r.text());
    } catch (e) { op.avisar && op.avisar(e.message); }
  }

  // ------------------------------------------------------------------ eventos do vídeo
  v.addEventListener("playing", () => carregando.classList.remove("ver"));
  v.addEventListener("waiting", () => carregando.classList.add("ver"));
  v.addEventListener("play", () => { $('[data-a="play"]').innerHTML = svg("pausa"); });
  v.addEventListener("pause", () => { $('[data-a="play"]').innerHTML = svg("play"); });
  v.addEventListener("loadeddata", () => {
    // HEVC que o Windows não decodifica às vezes "toca" só o som, com a imagem preta.
    if ((modo === "copiar" || jeito === "direto") && f.copiar === "hevc" && !v.videoWidth) falhou();
  });
  v.addEventListener("error", () => { if (v.getAttribute("src") && !hls) falhou(); });
  v.addEventListener("timeupdate", () => {
    if (trocando) return;
    const t = agora();
    if (Math.abs(t - ultimoSalvo) >= 5) {
      ultimoSalvo = t;
      if (t > 30 && t < D - 60) Prefs.gravar("pos." + id, Math.floor(t)); else Prefs.gravar("pos." + id, null);
    }
  });
  v.addEventListener("ended", () => {
    if (D && agora() < D - 3) {                // acabou o trecho, não o vídeo: segue no próximo
      if (jeito === "hls" && !trocando) carregar(agora() + 0.05);
      return;
    }
    Prefs.gravar("pos." + id, null);
    op.aoTerminar && op.aoTerminar();
  });
  v.addEventListener("click", (e) => {
    e.stopPropagation(); fecharMenu();
    // Clique na faixa em volta da imagem (fora da tela cheia): fecha, como numa foto.
    const r = lugarDaImagem(v, preenchendo), c = v.getBoundingClientRect(), x = e.clientX - c.left, y = e.clientY - c.top;
    if (v.videoWidth && !document.fullscreenElement && op.aoFora && (x < r.x || x > r.x + r.w || y < r.y || y > r.y + r.h)) return op.aoFora();
    if (v.paused) v.play(); else v.pause(); });
  v.addEventListener("dblclick", (e) => { e.stopPropagation(); telaCheia(); });

  function falhou() {
    if (destruido) return;
    const onde = trocando ? alvo : agora();
    if (jeito === "direto") {                  // o navegador não tocou o arquivo: o app prepara
      jeito = "hls"; sessao = null; carga = null;
      if (f.copiar === "hevc") { hevcNaoToca = true; modo = "converter"; }
      v.removeAttribute("src");
      carregar(onde);
      return;
    }
    if (hls) { hls.destroy(); hls = null; trecho = null; }
    trocando = false;
    if (modo === "copiar") {
      if (f.copiar === "hevc") hevcNaoToca = true;
      modo = "converter";
      carregar(onde);
      return;
    }
    destruir();
    op.aoErro && op.aoErro("Não consegui tocar este vídeo, nem preparando na hora.");
  }

  // ------------------------------------------------------------------ barra de tempo
  const ponto = (e) => { const r = trilho.getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)); };
  trilho.addEventListener("pointermove", (e) => {
    const p = ponto(e);
    balao.textContent = tempo(p * D);
    balao.style.left = p * 100 + "%";
    if (arrastando) { arrastando.p = p; desenhar(p * D); }
  });
  trilho.addEventListener("pointerdown", (e) => {
    e.stopPropagation();
    trilho.setPointerCapture(e.pointerId);
    arrastando = { p: ponto(e) };
    trilho.classList.add("arrastando");
    desenhar(arrastando.p * D);
  });
  trilho.addEventListener("pointerup", () => {
    if (!arrastando) return;
    const p = arrastando.p;
    arrastando = null;
    trilho.classList.remove("arrastando");
    carregar(p * D);
  });
  trilho.addEventListener("click", (e) => e.stopPropagation());

  // ------------------------------------------------------------------ botões e menus
  function fecharMenu() { menuEl.classList.remove("ver"); menuEl.innerHTML = ""; }
  function abrirMenu(titulo, opcoes, atual, escolher) {
    if (menuEl.classList.contains("ver") && menuEl.dataset.t === titulo) return fecharMenu();
    menuEl.dataset.t = titulo;
    menuEl.innerHTML = `<div class="t"></div>` + opcoes.map((o, i) =>
      `<button data-i="${i}" class="${o.valor === atual ? "sim" : ""}"><span class="ok">${o.valor === atual ? svg("check", 18) : ""}</span><span></span></button>`).join("");
    menuEl.querySelector(".t").textContent = titulo;
    menuEl.querySelectorAll("button").forEach((b, i) => {
      b.lastChild.textContent = opcoes[i].nome;
      b.onclick = (e) => { e.stopPropagation(); fecharMenu(); escolher(opcoes[i].valor); };
    });
    menuEl.classList.add("ver");
  }

  let somaPulos = 0, relogioPulo = 0;
  function pular(s) {                            // vários cliques seguidos somam: 3 cliques = 30 s
    const base = trocando ? alvo : agora();
    if (jeito !== "hls" || (trecho && base + s >= trecho.inicio && base + s < trecho.ate - 0.5 && !trocando)) { carregar(base + s); return; }
    somaPulos += s;
    clearTimeout(relogioPulo);
    desenhar(Math.max(0, base + somaPulos));
    relogioPulo = setTimeout(() => { const n = somaPulos; somaPulos = 0; carregar(base + n); }, 250);
  }

  function telaCheia() {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else el.requestFullscreen().catch(() => {});
  }
  const aoMudarTela = () => { $('[data-a="tela"]').innerHTML = svg(document.fullscreenElement ? "sairTelaCheia" : "telaCheia"); };
  document.addEventListener("fullscreenchange", aoMudarTela);

  function mudo(sim = !v.muted) {
    v.muted = sim;
    Prefs.gravar("mudo", sim);
    $('[data-a="mudo"]').innerHTML = svg(sim || v.volume === 0 ? "mudo" : "volume");
  }
  mudo(v.muted);

  el.querySelector(".controles").addEventListener("click", (e) => {
    e.stopPropagation();
    const a = e.target.closest("[data-a]");
    if (!a) return fecharMenu();
    const acao = a.dataset.a;
    if (acao === "play") { if (v.paused) v.play(); else v.pause(); }
    else if (acao === "volta") pular(-10);
    else if (acao === "avanca") pular(10);
    else if (acao === "mudo") mudo();
    else if (acao === "tela") telaCheia();
    else if (acao === "seguinte") op.aoSeguinte && op.aoSeguinte();
    else if (acao === "audio") {
      abrirMenu("Áudio", f.audios.map((x) => ({ nome: x.nome + (x.canais ? ` (${x.canais})` : ""), valor: x.indice })), audio,
        (i) => { if (i === audio) return;
          const onde = agora();
          audio = i;
          if (jeito === "direto") { jeito = "hls"; sessao = null; v.removeAttribute("src"); }
          if (hls) { hls.destroy(); hls = null; trecho = null; }
          carregar(onde); });
    } else if (acao === "preencher") {
      preencher();
    } else if (acao === "melhorar") {
      melhorar();
    } else if (acao === "legenda") {
      abrirMenu("Legendas", [{ nome: "Desligadas", valor: null },
        ...f.legendas.filter((x) => x.texto).map((x) => ({ nome: x.nome + (x.forcada ? " (só falas estrangeiras)" : ""), valor: x.indice }))],
        legenda, usarLegenda);
    }
  });
  $(".vol").addEventListener("input", (e) => {
    v.volume = +e.target.value; Prefs.gravar("volume", v.volume);
    if (v.muted && v.volume > 0) mudo(false); else mudo(v.muted);
  });
  $(".vol").addEventListener("click", (e) => e.stopPropagation());

  // v0.20.0: nitidez, luz e cor na hora. A escolha vale para os próximos vídeos.
  let pararMelhora = null, pararNitidez = null;
  // Vídeo menor que a tela: ampliado com nitidez, sozinho (a varinha, que também mexe na luz e na cor, continua sendo escolha sua).
  function nitidezSozinha() {
    const precisa = !pararMelhora && !destruido && v.videoWidth && lugarDaImagem(v, preenchendo).escala * (window.devicePixelRatio || 1) > 1.15;
    if (precisa && !pararNitidez && !semNitidez) pararNitidez = melhorarImagem(v, { so: "nitidez", preencher: () => preenchendo, aoDesistir: () => { pararNitidez = null; semNitidez = true; } });
    else if (!precisa && pararNitidez) { pararNitidez(); pararNitidez = null; }
  }
  let semNitidez = false;
  function melhorar(sim = !pararMelhora, falar = true) {
    if (pararMelhora) { pararMelhora(); pararMelhora = null; }
    if (pararNitidez) { pararNitidez(); pararNitidez = null; }
    if (sim) pararMelhora = melhorarImagem(v, { preencher: () => preenchendo });
    else nitidezSozinha();
    if (sim && !pararMelhora && falar && op.avisar) op.avisar("Este PC não conseguiu melhorar a imagem.");
    $('[data-a="melhorar"]').classList.toggle("ligado", !!pararMelhora);
    Prefs.gravar("video.melhorar", !!pararMelhora);
    if (falar && pararMelhora && op.avisar) op.avisar("Imagem melhorada: nitidez, luz e cor. Clique de novo para comparar.");
  }
  // v0.20.1: o vídeo ocupa a tela toda. Com faixas dos lados, dá para preencher cortando as sobras (menos quando cortaria demais).
  const pararFundo = fundoDoVideo(v);
  function ajustarTela() {
    if (!v.videoWidth || !v.clientWidth) return;
    const a = lugarDaImagem(v), b = lugarDaImagem(v, true), corta = 1 - (a.escala / b.escala), serve = corta > .01 && corta < .45;
    $('[data-a="preencher"]').style.display = serve ? "" : "none";
    preenchendo = serve && Prefs.ler("video.preencher", false);
    el.classList.toggle("preencher", preenchendo);
    $('[data-a="preencher"]').classList.toggle("ligado", preenchendo);
    nitidezSozinha();
  }
  function preencher() {
    if ($('[data-a="preencher"]').style.display === "none") return;
    Prefs.gravar("video.preencher", !preenchendo); ajustarTela();
  }
  const olhoTela = new ResizeObserver(ajustarTela);
  olhoTela.observe(v);
  v.addEventListener("loadedmetadata", ajustarTela);
  v.addEventListener("resize", ajustarTela);
  function destruir() {
    if (pararMelhora) pararMelhora();
    if (pararNitidez) pararNitidez();
    pararNitidez = pararMelhora = null; olhoTela.disconnect(); pararFundo();
    if (destruido) return;
    destruido = true;
    cancelAnimationFrame(animacao);
    clearTimeout(relogioCarga); clearTimeout(relogioPulo);
    if (hls) { hls.destroy(); hls = null; }
    document.removeEventListener("fullscreenchange", aoMudarTela);
    if (document.fullscreenElement === el) document.exitFullscreen().catch(() => {});
    v.removeAttribute("src");
    try { v.load(); } catch (e) {}
    el.remove();
    post("/api/assistir/parar").catch(() => {});
  }

  // ------------------------------------------------------------------ começar
  if (Prefs.ler("video.melhorar", false)) melhorar(true, false);
  if (legenda != null) usarLegenda(legenda); else $('[data-a="legenda"]').classList.remove("ligado");
  const salvo = Prefs.ler("pos." + id, null);
  if (salvo && salvo < D - 60) {
    carregar(salvo);
    op.avisar && op.avisar(`Continuando de onde você parou (${tempo(salvo)})`, { rotulo: "Do início", acao: () => carregar(0) });
  } else carregar(0);

  return {
    video: v, destruir, telaCheia, melhorar: () => melhorar(), preencher,
    alternar: () => { if (v.paused) v.play(); else v.pause(); },
    pular,
    mudo: () => mudo(),
    legendas: () => { const l = f.legendas.find((x) => x.texto); usarLegenda(legenda != null ? null : (f.legenda_padrao ?? (l ? l.indice : null))); },
  };
}
