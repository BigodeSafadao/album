// Trilha das apresentações de slides.
// Se houver músicas na pasta "musicas" (Ferramentas → Música das apresentações), elas tocam em ordem
// aleatória, sem repetir as últimas, cada apresentação começando num ponto diferente, e uma emenda
// na outra. Sem músicas, o próprio app compõe na hora uma música instrumental calma.
// O volume é baixo de propósito: a música é um som ambiente, as fotos são o destaque.
import { Prefs } from "./util.js";

const VOLUME_GERADA = 0.5;   // antes do compressor e do filtro (o resultado final fica baixinho)
const VOLUME_ARQUIVO = 0.18; // no volume padrão (30): uma música normal fica ~15 dB abaixo do original
export const VOLUME_PADRAO = 30;   // 0 a 100, em Ferramentas e na barra da apresentação
const ABAFADO = 0.06;        // fração do volume enquanto um vídeo toca com som (quase some)
const DESCIDA_VIDEO = 2.5;   // segundos para a música abaixar quando entra um vídeo (e voltar depois)
const EMENDA = 3;            // segundos de transição entre uma música e a próxima
const BATIDA = 0.82;         // segundos por tempo (~73 por minuto)
const PASSOS_POR_ACORDE = 16; // colcheias: 8 tempos por acorde

// Sequências de acordes que soam acolhedoras: [nota do baixo (MIDI), notas do acorde (0 = Dó … 11 = Si)].
const PROGRESSOES = [
  [[48, [0, 4, 7, 11, 2]], [45, [9, 0, 4, 7]], [41, [5, 9, 0, 4]], [43, [7, 11, 2, 9]]],   // Dó: C9 Am7 F7M G6
  [[41, [5, 9, 0, 4]], [43, [7, 11, 2, 4]], [40, [4, 7, 11, 2]], [45, [9, 0, 4, 7]]],      // F7M G6 Em7 Am7
  [[50, [2, 6, 9, 1]], [47, [11, 2, 6, 9]], [43, [7, 11, 2, 6]], [45, [9, 1, 4, 6]]],      // Ré: D7M Bm7 G7M A6
  [[43, [7, 11, 2, 6]], [40, [4, 7, 11, 2]], [36, [0, 4, 7, 11]], [38, [2, 6, 9, 0]]],     // Sol: G7M Em7 C7M D7
];

const freq = (n) => 440 * Math.pow(2, (n - 69) / 12);
const naFaixa = (classes, de, ate) => {
  const r = [];
  for (let n = de; n <= ate; n++) if (classes.includes(n % 12)) r.push(n);
  return r;
};
const sortear = (lista) => lista[Math.floor(Math.random() * lista.length)];

function reverberacao(ctx, segundos = 3.2) {
  const tam = Math.floor(ctx.sampleRate * segundos);
  const buf = ctx.createBuffer(2, tam, ctx.sampleRate);
  for (let c = 0; c < 2; c++) {
    const d = buf.getChannelData(c);
    for (let i = 0; i < tam; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / tam, 2.6);
  }
  const conv = ctx.createConvolver();
  conv.buffer = buf;
  return conv;
}

export function criarTrilha(chave = null) {
  let ctx = null, saida = null, entrada = null, filtroFundo = null;
  let modo = null;            // "gerada" | "arquivos"
  let relogio = null, proximo = 0, passo = 0, prog = null, acorde = 0, melodia = 0;
  let lista = [], decks = [], cadeiaArquivo = null, erros = 0;
  let preferida = null;       // música escolhida para este momento (toca primeiro, desde o começo)
  let ligada = false, pausada = false, abafada = false, encerrada = false, iniciando = null;
  let volume = Prefs.ler("slides.volume", VOLUME_PADRAO);

  const fator = () => Math.max(0, volume) / VOLUME_PADRAO;
  const alvo = () => (!ligada || pausada || encerrada ? 0
    : (modo === "arquivos" ? VOLUME_ARQUIVO : 1) * fator() * (abafada ? ABAFADO : 1));

  function rampa(param, valor, segundos) {
    const t = ctx.currentTime;
    param.cancelScheduledValues(t);
    param.setValueAtTime(param.value, t);
    param.linearRampToValueAtTime(valor, t + Math.max(0.02, segundos));
  }

  function aplicarVolume(segundos = 1.2) {
    if (!ctx || !saida) return;
    rampa(saida.gain, alvo(), segundos);
    // Em silêncio (pausa/desligada), as músicas param de verdade; ao voltar, continuam de onde estavam.
    if (alvo() > 0) for (const d of decks) { if (d.audio.paused && !d.saindo) d.audio.play().catch(() => {}); }
    else setTimeout(() => { if (alvo() === 0) for (const d of decks) d.audio.pause(); }, segundos * 1000 + 50);
  }

  // O navegador só deixa tocar som depois de um clique/tecla; se ainda não deixou, tenta de novo no próximo.
  function destravar() {
    if (!ctx || ctx.state !== "suspended") return;
    ctx.resume().catch(() => {});
  }

  function montar() {
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    saida = ctx.createGain();
    saida.gain.value = 0;
    saida.connect(ctx.destination);
    for (const ev of ["pointerdown", "keydown"]) window.addEventListener(ev, destravar, true);
  }

  function montarGerada() {
    // vozes → (seco + reverb) → filtro suave → compressor → volume geral
    const comp = ctx.createDynamicsCompressor();
    comp.threshold.value = -24; comp.ratio.value = 3; comp.attack.value = 0.02; comp.release.value = 0.4;
    const suave = ctx.createBiquadFilter();
    suave.type = "lowpass"; suave.frequency.value = 3200; suave.Q.value = 0.5;
    const nivel = ctx.createGain();
    nivel.gain.value = VOLUME_GERADA * 0.85; // o volume escolhido entra em "saida"
    suave.connect(comp); comp.connect(nivel); nivel.connect(saida);
    entrada = ctx.createGain();
    const seco = ctx.createGain(); seco.gain.value = 0.75;
    const molhado = ctx.createGain(); molhado.gain.value = 0.45;
    const rev = reverberacao(ctx);
    entrada.connect(seco); seco.connect(suave);
    entrada.connect(rev); rev.connect(molhado); molhado.connect(suave);
    filtroFundo = ctx.createBiquadFilter();
    filtroFundo.type = "lowpass"; filtroFundo.frequency.value = 900; filtroFundo.Q.value = 0.3;
    filtroFundo.connect(entrada);
    prog = sortear(PROGRESSOES);
    melodia = 0;
    proximo = ctx.currentTime + 0.3;
    passo = 0;
    relogio = setInterval(agendar, 120);
    agendar();
  }

  // Uma nota "de piano": som limpo que bate e vai sumindo devagar.
  function piano(nota, t, forca) {
    const f = freq(nota);
    const env = ctx.createGain();
    env.gain.setValueAtTime(0.0001, t);
    env.gain.exponentialRampToValueAtTime(0.16 * forca, t + 0.012);
    env.gain.exponentialRampToValueAtTime(0.05 * forca, t + 0.5);
    env.gain.exponentialRampToValueAtTime(0.0001, t + 3.4);
    env.connect(entrada);
    const partes = [["sine", 1, 1], ["triangle", 1, 0.28], ["sine", 2, 0.12], ["sine", 3, 0.03]];
    for (const [tipo, mult, ganho] of partes) {
      const o = ctx.createOscillator(); o.type = tipo; o.frequency.value = f * mult;
      o.detune.value = (Math.random() - 0.5) * 4;
      const g = ctx.createGain(); g.gain.value = ganho;
      if (mult > 1) { // os harmônicos somem mais rápido (fica mais macio)
        g.gain.setValueAtTime(ganho, t);
        g.gain.exponentialRampToValueAtTime(0.0001, t + 1.2 / mult);
      }
      o.connect(g); g.connect(env);
      o.start(t); o.stop(t + 3.5);
    }
  }

  // Fundo: notas longas, entrando e saindo devagar.
  function fundo(notas, t, dur) {
    for (const n of notas) {
      const env = ctx.createGain();
      env.gain.setValueAtTime(0.0001, t);
      env.gain.linearRampToValueAtTime(0.035, t + 2.2);
      env.gain.setValueAtTime(0.035, t + dur - 0.2);
      env.gain.linearRampToValueAtTime(0.0001, t + dur + 1.8);
      env.connect(filtroFundo);
      for (const [tipo, desafino] of [["sine", -5], ["triangle", 6]]) {
        const o = ctx.createOscillator(); o.type = tipo; o.frequency.value = freq(n); o.detune.value = desafino;
        const g = ctx.createGain(); g.gain.value = tipo === "sine" ? 1 : 0.35;
        o.connect(g); g.connect(env);
        o.start(t); o.stop(t + dur + 2);
      }
    }
  }

  function baixo(nota, t, dur) {
    const env = ctx.createGain();
    env.gain.setValueAtTime(0.0001, t);
    env.gain.linearRampToValueAtTime(0.11, t + 0.08);
    env.gain.exponentialRampToValueAtTime(0.03, t + dur * 0.8);
    env.gain.linearRampToValueAtTime(0.0001, t + dur + 0.6);
    env.connect(entrada);
    const o = ctx.createOscillator(); o.type = "sine"; o.frequency.value = freq(nota);
    o.connect(env); o.start(t); o.stop(t + dur + 0.7);
  }

  function agendar() {
    if (!ctx || ctx.state !== "running") return;
    const colcheia = BATIDA / 2;
    while (proximo < ctx.currentTime + 0.8) {
      const t = proximo;
      const noAcorde = passo % PASSOS_POR_ACORDE;
      if (noAcorde === 0) {
        acorde = (passo / PASSOS_POR_ACORDE) % prog.length;
        // A cada volta completa, às vezes troca a sequência (para não cansar).
        if (acorde === 0 && passo > 0 && Math.random() < 0.35) prog = sortear(PROGRESSOES);
        const [b, classes] = prog[acorde];
        const dur = PASSOS_POR_ACORDE * colcheia;
        baixo(b, t, dur);
        fundo(naFaixa(classes, 55, 67).slice(0, 4), t, dur);
      }
      const classes = prog[acorde][1];
      const notas = naFaixa(classes, 67, 86);
      // Melodia que anda em passinhos pelas notas do acorde; mais notas nos tempos, menos no meio.
      const chance = noAcorde % 4 === 0 ? 0.7 : noAcorde % 2 === 0 ? 0.42 : 0.16;
      const respiro = noAcorde >= 12 && Math.random() < 0.5; // fim de frase: pausa
      if (!respiro && Math.random() < chance) {
        melodia = Math.max(0, Math.min(notas.length - 1, melodia + sortear([-2, -1, -1, 0, 1, 1, 2])));
        const humano = (Math.random() - 0.5) * 0.03;
        piano(notas[melodia], t + Math.max(0, humano), noAcorde % 4 === 0 ? 1 : 0.65 + Math.random() * 0.2);
        // De vez em quando, uma segunda nota junto (um "acorde" na mão direita).
        if (noAcorde === 0 && Math.random() < 0.5 && melodia >= 2) piano(notas[melodia - 2], t + 0.02, 0.5);
      }
      proximo += colcheia;
      passo++;
    }
  }

  // ------------------------------------------------------------ músicas da pasta

  // Sorteia a próxima música, sem repetir as que tocaram por último (nem entre uma apresentação e outra).
  function escolher() {
    if (preferida && lista.includes(preferida)) {
      const nome = preferida;
      preferida = null;
      return nome;
    }
    const recentes = Prefs.ler("slides.recentes", []);
    const guardar = Math.floor(lista.length / 2);
    let opcoes = lista.filter((n) => !recentes.includes(n));
    if (!opcoes.length) opcoes = lista.filter((n) => n !== recentes[recentes.length - 1]);
    if (!opcoes.length) opcoes = lista;
    const nome = sortear(opcoes);
    Prefs.gravar("slides.recentes", [...recentes.filter((n) => n !== nome), nome].slice(-Math.max(1, guardar)));
    return nome;
  }

  function montarArquivos() {
    // Agudos um pouco mais suaves e picos domados: a música fica "no fundo", sem chamar atenção.
    const agudos = ctx.createBiquadFilter();
    agudos.type = "highshelf"; agudos.frequency.value = 3500; agudos.gain.value = -5;
    const comp = ctx.createDynamicsCompressor();
    comp.threshold.value = -28; comp.ratio.value = 3; comp.attack.value = 0.03; comp.release.value = 0.5;
    agudos.connect(comp); comp.connect(saida);
    cadeiaArquivo = agudos;
  }

  function tocarFaixa(primeira) {
    if (encerrada || !lista.length) return;
    const veioEscolhida = !!preferida;
    const nome = escolher();
    const audio = new Audio();
    audio.preload = "auto";
    const ganho = ctx.createGain();
    ganho.gain.value = 0;
    ctx.createMediaElementSource(audio).connect(ganho);
    ganho.connect(cadeiaArquivo);
    const deck = { audio, ganho, saindo: false };
    decks.push(deck);
    const largar = () => {
      deck.saindo = true;
      audio.pause(); audio.removeAttribute("src"); audio.load();
      try { ganho.disconnect(); } catch { /* já solto */ }
      decks = decks.filter((d) => d !== deck);
    };
    const seguir = () => {
      if (deck.saindo || encerrada) return;
      deck.saindo = true;
      tocarFaixa(false);
      rampa(ganho.gain, 0, EMENDA);
      setTimeout(largar, EMENDA * 1000 + 200);
    };
    audio.addEventListener("loadedmetadata", () => {
      // A primeira começa num ponto qualquer da música (até 35%): cada apresentação soa diferente.
      if (primeira && !veioEscolhida && isFinite(audio.duration) && audio.duration > 60) audio.currentTime = audio.duration * Math.random() * 0.35;
      erros = 0;
      if (alvo() > 0) audio.play().catch(() => {});
      rampa(ganho.gain, 1, primeira ? 4 : EMENDA);
    }, { once: true });
    audio.ontimeupdate = () => {
      if (isFinite(audio.duration) && audio.duration - audio.currentTime < EMENDA + 0.3) seguir();
    };
    audio.onended = seguir;
    audio.onerror = () => {
      largar();
      if (++erros < lista.length) setTimeout(() => tocarFaixa(primeira), 300);
    };
    audio.src = `/api/musicas/${encodeURIComponent(nome)}`;
  }

  async function iniciar() {
    if (iniciando) return iniciando;
    iniciando = (async () => {
      montar();
      let escolhida = null;
      try {
        const r = await fetch("/api/musicas" + (chave ? `?chave=${encodeURIComponent(chave)}` : ""));
        if (r.ok) { const j = await r.json(); lista = j.musicas || []; escolhida = j.escolhida ?? null; }
      } catch { /* sem lista: usa a gerada */ }
      if (encerrada) return;
      if (escolhida === "") { modo = "nenhuma"; return; }       // "sem música" escolhido para este momento
      preferida = escolhida;
      if (lista.length) {
        modo = "arquivos";
        montarArquivos();
        tocarFaixa(true);
      } else {
        modo = "gerada";
        montarGerada();
      }
      destravar();
      aplicarVolume(3);
    })();
    return iniciando;
  }

  return {
    ligar(sim) {
      ligada = sim;
      if (sim && !ctx) iniciar();
      else { destravar(); aplicarVolume(sim ? 1.5 : 0.8); }
    },
    pausar(sim) { pausada = sim; aplicarVolume(sim ? 0.6 : 1.2); },
    // Entra um vídeo com som: a música abaixa devagar; sai o vídeo: ela volta devagar.
    abafar(sim) { if (abafada !== sim) { abafada = sim; aplicarVolume(DESCIDA_VIDEO); } },
    volume(v) { volume = v; Prefs.gravar("slides.volume", v); aplicarVolume(0.3); },
    parar() {
      if (encerrada) return;
      encerrada = true;
      for (const ev of ["pointerdown", "keydown"]) window.removeEventListener(ev, destravar, true);
      aplicarVolume(1);
      setTimeout(() => {
        clearInterval(relogio);
        for (const d of decks) { d.audio.pause(); d.audio.removeAttribute("src"); d.audio.load(); }
        if (ctx) ctx.close().catch(() => {});
      }, 1200);
    },
  };
}
