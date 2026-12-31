// Player dos vídeos que o navegador não toca direto (ex.: MKV com HEVC, como os episódios de anime).
// O app prepara o vídeo "ao vivo", a partir do ponto que você escolhe: por isso a barra de tempo
// é nossa (o navegador não sabe a duração de um vídeo que ainda está sendo preparado).
import { api, post } from "./api.js";
import { svg } from "./icones.js";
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
  let modo = f.copiar === "h264" || (f.copiar === "hevc" && !hevcNaoToca && suportaHevc(f.video.bits)) ? "copiar" : "converter";
  let audio = f.audio_padrao;
  let legenda = Prefs.ler("legendas", true) ? f.legenda_padrao : null;
  let offset = 0, cues = [], destruido = false, arrastando = null, animacao = 0, ultimoSalvo = 0;

  const el = document.createElement("div");
  el.className = "player";
  el.innerHTML = `
    <video playsinline autoplay></video>
    <div class="legenda-tela"></div>
    <div class="carregando"><div class="girando"></div><div class="txt"></div></div>
    <div class="controles">
      <div class="linha-tempo"><div class="trilho"><div class="buffer"></div><div class="feito"></div></div><div class="bolinha"></div><div class="balao"></div></div>
      <div class="botoes">
        <button data-a="play" title="Tocar/pausar (Espaço)">${svg("pausa")}</button>
        <button data-a="volta" title="Voltar 10 s (J)">${svg("recomecar", 22)}</button>
        <button data-a="mudo" title="Som (M)">${svg("volume")}</button>
        <input class="vol" type="range" min="0" max="1" step="0.05" title="Volume" />
        <span class="vol-num" title="Volume"></span>
        <span class="tempo"></span>
        <span class="espaco"></span>
        <button data-a="seguinte" class="seguinte" title="Próximo episódio">${svg("seguinte")}<span></span></button>
        <button data-a="audio" title="Idioma do áudio">${svg("audio")}</button>
        <button data-a="legenda" title="Legendas (C)">${svg("legenda")}</button>
        <button data-a="tela" title="Tela cheia (Enter)">${svg("telaCheia")}</button>
      </div>
    </div>
    <div class="menu-player"></div>`;
  caixa.appendChild(el);
  const $ = (s) => el.querySelector(s);
  const v = $("video"), tela = $(".legenda-tela"), carregando = $(".carregando"), menuEl = $(".menu-player");
  const feito = $(".feito"), buffer = $(".buffer"), bolinha = $(".bolinha"), balao = $(".balao"), trilho = $(".linha-tempo");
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

  function carregar(t) {
    t = Math.min(Math.max(0, t), Math.max(0, D - 1));
    offset = t;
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
    let fim = offset;
    try { if (v.buffered.length) fim = offset + v.buffered.end(v.buffered.length - 1); } catch (e) {}
    buffer.style.width = (D ? Math.min(1, fim / D) : 0) * 100 + "%";
    $(".tempo").textContent = `${tempo(t)} / ${tempo(D)}`;
    if (cues.length) {
      const txt = cues.filter((c) => c.a <= t && t < c.b).map((c) => c.txt).join("\n");
      if (tela.textContent !== txt) tela.textContent = txt;
    } else if (tela.textContent) tela.textContent = "";
  }

  function laco() {
    if (destruido) return;
    if (!arrastando) desenhar();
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
    if (modo === "copiar" && f.copiar === "hevc" && !v.videoWidth) falhou();
  });
  v.addEventListener("error", () => { if (v.getAttribute("src")) falhou(); });
  v.addEventListener("timeupdate", () => {
    const t = agora();
    if (Math.abs(t - ultimoSalvo) >= 5) {
      ultimoSalvo = t;
      if (t > 30 && t < D - 60) Prefs.gravar("pos." + id, Math.floor(t)); else Prefs.gravar("pos." + id, null);
    }
  });
  v.addEventListener("ended", () => {
    if (D && agora() < D - 3) return;          // o trecho preparado acabou antes (raro): ignora
    Prefs.gravar("pos." + id, null);
    op.aoTerminar && op.aoTerminar();
  });
  v.addEventListener("click", (e) => { e.stopPropagation(); fecharMenu(); if (v.paused) v.play(); else v.pause(); });
  v.addEventListener("dblclick", (e) => { e.stopPropagation(); telaCheia(); });

  function falhou() {
    if (destruido) return;
    if (modo === "copiar") {
      if (f.copiar === "hevc") hevcNaoToca = true;
      modo = "converter";
      carregar(agora());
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
    else if (acao === "volta") carregar(agora() - 10);
    else if (acao === "mudo") mudo();
    else if (acao === "tela") telaCheia();
    else if (acao === "seguinte") op.aoSeguinte && op.aoSeguinte();
    else if (acao === "audio") {
      abrirMenu("Áudio", f.audios.map((x) => ({ nome: x.nome + (x.canais ? ` (${x.canais})` : ""), valor: x.indice })), audio,
        (i) => { if (i !== audio) { audio = i; carregar(agora()); } });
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

  function destruir() {
    if (destruido) return;
    destruido = true;
    cancelAnimationFrame(animacao);
    document.removeEventListener("fullscreenchange", aoMudarTela);
    if (document.fullscreenElement === el) document.exitFullscreen().catch(() => {});
    v.removeAttribute("src");
    try { v.load(); } catch (e) {}
    el.remove();
    post("/api/assistir/parar").catch(() => {});
  }

  // ------------------------------------------------------------------ começar
  if (legenda != null) usarLegenda(legenda); else $('[data-a="legenda"]').classList.remove("ligado");
  const salvo = Prefs.ler("pos." + id, null);
  if (salvo && salvo < D - 60) {
    carregar(salvo);
    op.avisar && op.avisar(`Continuando de onde você parou (${tempo(salvo)})`, { rotulo: "Do início", acao: () => carregar(0) });
  } else carregar(0);

  return {
    video: v, destruir, telaCheia,
    alternar: () => { if (v.paused) v.play(); else v.pause(); },
    pular: (s) => carregar(agora() + s),
    mudo: () => mudo(),
    legendas: () => { const l = f.legendas.find((x) => x.texto); usarLegenda(legenda != null ? null : (f.legenda_padrao ?? (l ? l.indice : null))); },
  };
}
