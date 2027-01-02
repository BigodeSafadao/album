// Linha do tempo: todas as fotos por data, mais novas primeiro.
// É a mesma para Fotos, Favoritos, Arquivo, Lixeira e cada álbum: muda só a "fonte".
// Para aguentar dezenas de milhares de fotos, só existe na página o que está perto da tela:
// os meses são pedidos ao app conforme se rola, e cada mês só desenha as miniaturas visíveis.

import { api } from "./api.js";
import { gravarPrevia, lerPrevia } from "./cache.js";
import { avisar } from "./estado.svelte.js";
import { svg } from "./icones.js";
import { duracao, nomeDia, nomeMes, Prefs } from "./util.js";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// op: { rolagem, conteudo, barra, balao, fonte, aoAbrir(chave, i), aoMudarSelecao(n), aoMudarZoom(nivel, max),
//       aoVazio(vazia), modoEscolha }
export function criarLinha(op) {
  const ALTURAS = [96, 140, 190, 250, 330];            // altura-alvo das fileiras em cada nível de zoom
  const GAP = 4, GAP_GRUPO = 24, CAB_MES = 64, CAB_DIA = 44, ENTRE_LINHAS = 8, FIM_MES = 24;
  const PAD_ESQ = 20, PAD_DIR = 76;
  const MARCA = { LIVE: 1, PILHA: 2, FAV: 4, SEM_MINI: 8 };
  // índices do item compacto que vem da API
  const ID = 0, DATA = 1, LARG = 2, ALT = 3, VIDEO = 4, DUR = 5, COR = 6, MARCAS = 7, NA_LIXEIRA = 8;
  let prazoLixeira = 30, relogioLixeira = null;   // Lixeira: contador de dias em cada item
  // Lixeira em "sai primeiro": agrupada pelo dia em que entrou (o mais antigo em cima), com quantos dias faltam.
  const ordem = op.ordem ? `&ordem=${encodeURIComponent(op.ordem)}` : "";
  const porSaida = op.ordem === "saida";
  const porRelevancia = op.ordem === "relevancia";   // busca e parecidas: um grupo só, a mais parecida primeiro
  function rotuloDia(dia) {
    if (porRelevancia) return op.rotuloGrupo || "Da mais parecida para a menos";
    if (!porSaida || !dia) return nomeDia(dia);
    const d = new Date(+dia.slice(0, 4), +dia.slice(5, 7) - 1, +dia.slice(8, 10)), h = new Date();
    const passados = Math.round((new Date(h.getFullYear(), h.getMonth(), h.getDate()) - d) / 864e5);
    const entrou = passados <= 0 ? "entrou hoje" : passados === 1 ? "entrou ontem" : `entrou em ${nomeDia(dia)}`;
    if (!(prazoLixeira > 0)) return entrou.charAt(0).toUpperCase() + entrou.slice(1);
    const restam = prazoLixeira - passados;
    return `${restam <= 0 ? "Sai hoje" : restam === 1 ? "Sai amanhã" : `Sai em ${restam} dias`} · ${entrou}`;
  }
  const rotuloMes = (chave) => (porRelevancia ? (op.tituloGrupo || "Mais parecidas primeiro")
    : porSaida && chave ? `Entraram em ${nomeMes(chave)}` : nomeMes(chave));

  let meses = [];               // [{chave, n, itens, y, h, real, pos, dias, el, tiles, promessa}]
  let porChave = new Map();
  let alturaTotal = 0, largura = 0, alturaTela = 0;
  let nivel = Math.min(Math.max(Prefs.ler("zoom", 2), 0), ALTURAS.length - 1);
  let assinatura = null;
  let lugar = null;             // onde a pessoa estava (para voltar ao mesmo ponto depois de trocar de tela)
  let pedidosEmCurso = 0;
  let quadroPedido = false, barraSuja = true;
  let rolagem, conteudo, barra, balao, observador;
  const fonte = encodeURIComponent(op.fonte || "fotos");
  let ultimoClicado = null;     // {chave, i} para Shift + clique
  let balaoTimer = null, arrastandoBarra = false;
  const sel = new Set();
  const ouvintesSelecao = [];

  const H = () => ALTURAS[nivel];
  const diaDe = (item) => (item[DATA] ? item[DATA].slice(0, 10) : "");
  const indiceDe = (chave) => meses.findIndex(m => m.chave === chave);

  function aspecto(item) {
    const a = item[LARG] && item[ALT] ? item[LARG] / item[ALT] : 4 / 3;
    return Math.min(Math.max(a, 0.5), 2.6);
  }

  // ------------------------------------------------------------------ medidas

  function estimar(m) {
    const h = H();
    const porFileira = Math.max(1, (largura + GAP) / (1.3 * h + GAP));
    const fileiras = Math.ceil(m.n / porFileira);
    return CAB_MES + fileiras * (h + GAP) + Math.ceil(fileiras * 0.7) * (CAB_DIA + ENTRE_LINHAS) + FIM_MES;
  }

  // Fileiras "justificadas" (como no Google Fotos): cada fileira enche a largura toda.
  function justificar(itens, ini, fim, W, h) {
    const filas = [];
    let i = ini;
    while (i < fim) {
      let soma = 0, j = i;
      while (j < fim) {
        soma += aspecto(itens[j]); j++;
        if (soma * h + (j - i - 1) * GAP >= W) break;
      }
      const gaps = (j - i - 1) * GAP;
      const cheia = soma * h + gaps >= W;
      filas.push({ ini: i, fim: j, alt: cheia ? (W - gaps) / soma : h, cheia, larg: cheia ? W : soma * h + gaps });
      i = j;
    }
    return filas;
  }

  // Largura do título do dia ("seg., 23 de dez. de 2024") + o ✓, para dois dias lado a lado não se encavalarem.
  const medidas = new Map();
  let regua = null;
  function larguraTitulo(dia) {
    let w = medidas.get(dia);
    if (w === undefined) {
      regua = regua || document.createElement("canvas").getContext("2d");
      regua.font = `500 14px ${getComputedStyle(document.body).fontFamily}`;
      w = Math.ceil(regua.measureText(rotuloDia(dia)).width) + 34;
      medidas.set(dia, w);
    }
    return w;
  }

  // Posição de cada miniatura do mês. Dias com poucas fotos ficam lado a lado na mesma linha.
  function montar(m) {
    const W = largura, h = H(), itens = m.itens, n = itens.length;
    const pos = new Float32Array(n * 4);
    const dias = [];
    let curY = CAB_MES, curH = 0, curX = 0, aberta = false;
    let g = 0;
    while (g < n) {
      const dia = diaDe(itens[g]);
      let fim = g + 1;
      while (fim < n && diaDe(itens[fim]) === dia) fim++;
      const filas = justificar(itens, g, fim, W, h);
      const unica = filas.length === 1 && !filas[0].cheia;
      const larg = unica ? filas[0].larg : W;
      const ocupa = unica ? Math.min(Math.max(larg, larguraTitulo(dia)), W) : W;
      let x0;
      if (unica && aberta && curX + GAP_GRUPO + ocupa <= W) x0 = curX + GAP_GRUPO;
      else { curY += curH; curH = 0; x0 = 0; }
      dias.push({ dia, x: x0, y: curY, w: ocupa, ini: g, fim });
      let yy = curY + CAB_DIA;
      for (const f of filas) {
        let xf = x0;
        const alt = Math.round(f.alt);
        for (let k = f.ini; k < f.fim; k++) {
          let wf = aspecto(itens[k]) * f.alt;
          if (f.cheia && k === f.fim - 1) wf = x0 + W - xf;   // última da fileira fecha certinho na borda
          const x = Math.round(xf);
          pos[k * 4] = x; pos[k * 4 + 1] = yy; pos[k * 4 + 2] = Math.round(xf + wf) - x; pos[k * 4 + 3] = alt;
          xf += wf + GAP;
        }
        yy += alt + GAP;
      }
      curH = Math.max(curH, yy - curY + ENTRE_LINHAS);
      curX = x0 + ocupa; aberta = unica;
      g = fim;
    }
    m.pos = pos; m.dias = dias; m.real = true;
    m.h = curY + curH + FIM_MES;
    m.layoutDe = W + "x" + h;
    if (m.el) limparElemento(m);
  }

  function recalcular() {
    let y = 0;
    for (const m of meses) {
      if (m.itens && m.layoutDe !== largura + "x" + H()) montar(m);
      if (!m.itens) m.h = estimar(m);
      m.y = y; y += m.h;
    }
    alturaTotal = y;
    conteudo.style.height = (alturaTotal + 40) + "px";
    barraSuja = true;
  }

  // Ponto de referência para a tela não "pular" quando as alturas mudam.
  function ancora() {
    const topo = rolagem.scrollTop;
    const m = mesEm(topo);
    return m ? { chave: m.chave, desvio: topo - m.y, frac: m.h ? (topo - m.y) / m.h : 0 } : null;
  }
  function voltarAncora(a, proporcional) {
    if (!a) return;
    const m = porChave.get(a.chave);
    if (m) rolagem.scrollTop = m.y + (proporcional ? a.frac * m.h : a.desvio);
  }

  function mesEm(y) {
    let lo = 0, hi = meses.length - 1, r = null;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (meses[mid].y <= y) { r = meses[mid]; lo = mid + 1; } else hi = mid - 1;
    }
    return r;
  }

  // ------------------------------------------------------------------ dados

  async function carregarMeses() {
    const r = await api(`/api/linha/meses?fonte=${fonte}${ordem}`);
    mesesBrutos = r;
    const mudou = aplicarMeses(r);
    guardarPreviaDepois();
    return mudou;
  }

  // ------------------------------------------------------------------ prévia guardada (abrir na hora)
  // A tela guarda os meses e as fotos dos primeiros meses (até ~15 mil) no próprio navegador do app. Ao abrir,
  // desenha com isso na hora e, em seguida, confere com o app: o que mudou é trocado, o resto fica como está.
  const usaPrevia = !/^(busca|parecidas):/.test(fonte) && !fonte.startsWith("trancada");      // nada da Pasta trancada fica guardado no navegador
  const chavePrevia = `linha:${fonte}${ordem}`;
  let mesesBrutos = null, relogioPrevia = null;
  async function abrirPrevia() {
    if (!usaPrevia) return;
    const p = await lerPrevia(chavePrevia);
    if (!p || !p.meses || assinatura !== null) return;
    aplicarMeses(p.meses);
    let algum = false;
    for (const [chave, itens] of Object.entries(p.itens || {})) {
      const m = porChave.get(chave);
      if (m && !m.itens && Array.isArray(itens)) {
        m.itens = itens; m.n = itens.length; m.desatualizado = true;   // mostra já; confere quando aparecer
        montar(m);
        algum = true;
      }
    }
    if (algum) { recalcular(); pedirDesenho(); }
  }
  function guardarPreviaDepois() {
    if (!usaPrevia || !mesesBrutos) return;
    clearTimeout(relogioPrevia);
    relogioPrevia = setTimeout(() => {
      const itens = {};
      let total = 0;
      for (const m of meses) {
        if (!m.itens || m.desatualizado) continue;
        if (total + m.itens.length > 15000) break;
        itens[m.chave] = m.itens;
        total += m.itens.length;
      }
      gravarPrevia(chavePrevia, { meses: mesesBrutos, itens, quando: Date.now() });
    }, 2500);
  }

  function aplicarMeses(r) {
    if (r.prazo_lixeira != null && r.prazo_lixeira !== prazoLixeira) { prazoLixeira = r.prazo_lixeira; atualizarDiasLixeira(); }
    const nova = JSON.stringify(r.meses);
    if (nova === assinatura) return false;
    const primeira = assinatura === null;
    assinatura = nova;
    const a = primeira ? null : ancora();
    const antigos = porChave;
    meses = r.meses.map(([chave, n]) => {
      const v = antigos.get(chave);
      if (v) {
        antigos.delete(chave);
        // Mudou a quantidade (fotos chegando): mantém o que está na tela até a versão nova chegar.
        if (v.n !== n) { v.n = n; if (v.itens) v.desatualizado = true; }
        return v;
      }
      return { chave, n, itens: null, y: 0, h: 0, real: false, el: null, tiles: null, promessa: null };
    });
    for (const v of antigos.values()) if (v.el) v.el.remove();   // meses que sumiram
    porChave = new Map(meses.map(m => [m.chave, m]));
    op.aoVazio && op.aoVazio(meses.length === 0);
    recalcular();
    voltarAncora(a);
    pedirDesenho();
    return true;
  }

  // Pede os itens de alguns meses numa só ida ao app.
  function carregar(lista) {
    const faltam = lista.filter(m => (!m.itens || m.desatualizado) && !m.promessa);
    if (faltam.length) {
      const p = api(`/api/linha/itens?fonte=${fonte}${ordem}&meses=` + faltam.map(m => encodeURIComponent(m.chave)).join(","))
        .then(dados => receber(dados))
        .catch(e => { console.warn("linha:", e); })
        .finally(() => { for (const m of faltam) m.promessa = null; });
      for (const m of faltam) m.promessa = p;
    }
    return Promise.all(lista.map(m => m.promessa).filter(Boolean));
  }

  function receber(dados) {
    const topo = rolagem.scrollTop;
    let ajuste = 0;
    for (const [chave, itens] of Object.entries(dados)) {
      const m = porChave.get(chave);
      if (!m || (m.itens && !m.desatualizado)) continue;
      // Veio igual ao que já estava na tela (prévia guardada): não precisa redesenhar.
      if (m.itens && m.itens.length === itens.length && JSON.stringify(m.itens) === JSON.stringify(itens)) {
        m.desatualizado = false;
        continue;
      }
      const antes = m.h;
      m.itens = itens; m.n = itens.length; m.desatualizado = false;
      montar(m);
      if (m.y + antes <= topo) ajuste += m.h - antes;   // mês inteiro acima da tela: compensa
    }
    recalcular();
    if (ajuste) rolagem.scrollTop = topo + ajuste;
    pedirDesenho();
    guardarPreviaDepois();
  }

  function pedirVisiveis(topo, fundo) {
    if (pedidosEmCurso >= 2) return;
    const margem = alturaTela * 1.5;
    const centro = (topo + fundo) / 2;
    const candidatos = meses.filter(m => (!m.itens || m.desatualizado) && !m.promessa && m.y + m.h >= topo - margem && m.y <= fundo + margem * 1.5)
      .sort((a, b) => Math.abs(a.y + a.h / 2 - centro) - Math.abs(b.y + b.h / 2 - centro))
      .slice(0, 8);
    if (!candidatos.length) return;
    pedidosEmCurso++;
    carregar(candidatos).finally(() => { pedidosEmCurso--; pedirDesenho(); });
  }

  // ------------------------------------------------------------------ desenho

  function pedirDesenho() {
    if (quadroPedido) return;
    quadroPedido = true;
    requestAnimationFrame(() => { quadroPedido = false; desenhar(); });
  }

  function limparElemento(m) {
    if (!m.el) return;
    m.el.innerHTML = "";
    m.tiles = new Map();
    m.diasFeitos = false;
  }

  function desenhar() {
    if (!rolagem || rolagem.offsetParent === null) return;   // tela de Fotos escondida
    const topo = rolagem.scrollTop, fundo = topo + alturaTela;
    if (meses.length) lugar = ancora();
    pedirVisiveis(topo, fundo);
    const de = topo - alturaTela, ate = fundo + alturaTela;
    for (const m of meses) {
      const perto = m.y + m.h >= de && m.y <= ate;
      if (!perto) { if (m.el) { m.el.remove(); m.el = null; m.tiles = null; } continue; }
      if (!m.el) {
        m.el = document.createElement("section");
        m.el.className = "mes";
        m.el.dataset.k = m.chave;
        m.tiles = new Map();
        conteudo.appendChild(m.el);
      }
      m.el.style.cssText = `top:${m.y}px;height:${m.h}px;left:${PAD_ESQ}px;width:${largura}px`;
      m.el.classList.toggle("vazio-carregando", !m.real);
      if (!m.el.firstChild || !m.el.querySelector(".mes-titulo")) {
        m.el.insertAdjacentHTML("afterbegin", `<div class="mes-titulo">${esc(rotuloMes(m.chave))}</div>`);
      }
      if (!m.real) continue;
      if (!m.diasFeitos) desenharDias(m);
      desenharMiniaturas(m, de - m.y, ate - m.y);
    }
    if (barraSuja) desenharBarra();
    posicionarIndicador();
  }

  function desenharDias(m) {
    const f = document.createDocumentFragment();
    m.dias.forEach((d, k) => {
      const e = document.createElement("div");
      e.className = "dia";
      e.style.cssText = `left:${d.x}px;top:${d.y}px;max-width:${d.w}px`;
      e.innerHTML = `<button class="marcar" data-dia="${k}" title="Selecionar o dia">${svg("check", 16)}</button><span>${esc(rotuloDia(d.dia))}</span>`;
      f.appendChild(e);
    });
    m.el.appendChild(f);
    m.diasFeitos = true;
    atualizarDias(m);
  }

  function desenharMiniaturas(m, a, b) {
    const pos = m.pos, n = m.itens.length, h = H();
    // primeira miniatura que pode aparecer (as posições crescem para baixo)
    let lo = 0, hi = n;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (pos[mid * 4 + 1] + h < a) lo = mid + 1; else hi = mid; }
    const ini = lo;
    let fim = ini;
    while (fim < n && pos[fim * 4 + 1] <= b) fim++;
    for (const [i, el] of m.tiles) if (i < ini || i >= fim) { el.remove(); m.tiles.delete(i); }
    let f = null;
    for (let i = ini; i < fim; i++) {
      if (m.tiles.has(i)) continue;
      const el = criarMiniatura(m, i);
      m.tiles.set(i, el);
      (f || (f = document.createDocumentFragment())).appendChild(el);
    }
    if (f) m.el.appendChild(f);
  }

  function criarMiniatura(m, i) {
    const it = m.itens[i], k = i * 4, p = m.pos;
    const d = document.createElement("div");
    d.className = "t" + (sel.has(it[ID]) ? " marcada" : "");
    d.dataset.i = i;
    d.style.cssText = `left:${p[k]}px;top:${p[k + 1]}px;width:${p[k + 2]}px;height:${p[k + 3]}px` + (it[COR] ? `;--cor:${it[COR]}` : "");
    let html = `<button class="sel" tabindex="-1" title="Selecionar">${svg("check", 16)}</button>`;
    if (it[MARCAS] & MARCA.SEM_MINI) html += `<div class="quebrada">Não abre</div>`;
    else html += `<img decoding="async" alt="" src="/api/midias/${it[ID]}/miniatura">`;
    const selos = [];
    if (it[VIDEO]) selos.push(`${duracao(it[DUR])} ${svg("play", 16)}`);
    if (it[MARCAS] & MARCA.LIVE) selos.push("LIVE");
    if (it[MARCAS] & MARCA.PILHA) selos.push("RAW");
    if (selos.length) html += `<span class="selo">${selos.join(" · ")}</span>`;
    if (it[MARCAS] & MARCA.FAV) html += `<span class="fav">${svg("estrelaCheia", 18)}</span>`;
    if (it[NA_LIXEIRA]) html += `<span class="dias-lix" data-desde="${esc(it[NA_LIXEIRA])}"><i class="anel"><b></b></i><span class="txt"></span></span>`;
    d.innerHTML = html;
    if (it[NA_LIXEIRA]) pintarDiasLixeira(d.querySelector(".dias-lix"));
    const img = d.querySelector("img");
    if (img) {
      img.onload = () => img.classList.add("ok");
      img.onerror = () => { img.remove(); d.insertAdjacentHTML("beforeend", `<div class="quebrada">Sem miniatura ainda</div>`); };
    }
    return d;
  }

  // ------------------------------------------------------------------ lixeira: há quantos dias está lá

  // Conta do dia 1 (entrou hoje) até o prazo (30): a cor vai do branco ao vermelho, passando pelo amarelo.
  // Quando passa do prazo, o app manda o arquivo para a Lixeira do Windows.
  function pintarDiasLixeira(el) {
    const desde = new Date(el.dataset.desde.replace(" ", "T"));
    if (isNaN(desde)) return;
    const prazo = prazoLixeira > 0 ? prazoLixeira : 30;
    const passados = Math.max(0, (Date.now() - desde.getTime()) / 864e5);
    const dia = Math.min(Math.floor(passados) + 1, prazo);
    const p = prazo > 1 ? (dia - 1) / (prazo - 1) : 1;
    el.style.setProperty("--c", corDosDias(p));
    el.style.setProperty("--p", (dia / prazo * 100).toFixed(1));
    el.querySelector("b").textContent = dia;
    el.querySelector(".txt").textContent = prazoLixeira > 0 ? `de ${prazo} dias` : (dia === 1 ? "dia" : "dias");
    const entrou = desde.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
    let falta = "";
    if (prazoLixeira > 0) {
      const restam = Math.ceil(prazoLixeira - passados);
      falta = restam <= 1 ? " · vai para a Lixeira do Windows nas próximas horas"
                          : ` · vai para a Lixeira do Windows em ${restam} dias`;
    }
    el.title = `Dia ${dia} na lixeira (entrou em ${entrou})${falta}`;
    el.classList.toggle("quase", prazoLixeira > 0 && dia >= prazo - 2);
  }
  function corDosDias(p) {
    const paradas = [[0, [255, 255, 255]], [0.5, [255, 196, 64]], [0.8, [255, 120, 50]], [1, [255, 38, 38]]];
    for (let k = 1; k < paradas.length; k++) {
      const [p1, c1] = paradas[k], [p0, c0] = paradas[k - 1];
      if (p <= p1) {
        const t = (p - p0) / (p1 - p0);
        return `rgb(${c0.map((v, j) => Math.round(v + (c1[j] - v) * t)).join(",")})`;
      }
    }
    return "rgb(255,38,38)";
  }
  function atualizarDiasLixeira() {
    if (conteudo) for (const el of conteudo.querySelectorAll(".dias-lix")) pintarDiasLixeira(el);
  }

  // ------------------------------------------------------------------ barra de datas

  function desenharBarra() {
    barraSuja = false;
    for (const e of barra.querySelectorAll(".ano, .pt")) e.remove();
    const hb = barra.clientHeight;
    if (!alturaTotal || !hb) return;
    const f = document.createDocumentFragment();
    let anoAnterior = null, ultimoRotulo = -99, ultimoPonto = -99;
    for (const m of meses) {
      const y = (m.y / alturaTotal) * hb;
      const ano = m.chave.slice(0, 4);
      if (ano !== anoAnterior) {
        anoAnterior = ano;
        if (m.chave && y - ultimoRotulo >= 20) {
          const e = document.createElement("div");
          e.className = "ano"; e.style.top = Math.max(y, 8) + "px"; e.textContent = ano;
          f.appendChild(e); ultimoRotulo = y; ultimoPonto = y;
          continue;
        }
      }
      if (y - ultimoPonto >= 7 && y - ultimoRotulo >= 10) {
        const e = document.createElement("div");
        e.className = "pt"; e.style.top = y + "px";
        f.appendChild(e); ultimoPonto = y;
      }
    }
    barra.appendChild(f);
  }

  function posicionarIndicador() {
    const hb = barra.clientHeight;
    const y = alturaTotal ? (rolagem.scrollTop / alturaTotal) * hb : 0;
    barra.querySelector(".posicao").style.top = y + "px";
    return y;
  }

  function mostrarBalao(yBarra, texto, fixo) {
    balao.textContent = texto;
    balao.style.top = Math.min(Math.max(yBarra, 16), barra.clientHeight - 16) + "px";
    balao.classList.add("ver");
    clearTimeout(balaoTimer);
    if (!fixo) balaoTimer = setTimeout(() => balao.classList.remove("ver"), 900);
  }

  function mesDaBarra(yBarra) {
    const hb = barra.clientHeight;
    return mesEm((Math.min(Math.max(yBarra, 0), hb) / hb) * alturaTotal);
  }

  function irPelaBarra(yBarra) {
    const hb = barra.clientHeight;
    const alvo = (Math.min(Math.max(yBarra, 0), hb) / hb) * alturaTotal;
    rolagem.scrollTop = Math.min(alvo, alturaTotal + 40 - alturaTela);
  }

  function ligarBarra() {
    const yDe = (e) => e.clientY - barra.getBoundingClientRect().top;
    barra.addEventListener("pointerdown", (e) => {
      arrastandoBarra = true; barra.classList.add("arrastando");
      barra.setPointerCapture(e.pointerId);
      irPelaBarra(yDe(e));
    });
    barra.addEventListener("pointermove", (e) => {
      const y = yDe(e);
      barra.querySelector(".mira").style.top = y + "px";
      const m = mesDaBarra(y);
      if (m) mostrarBalao(y, nomeMes(m.chave), true);
      if (arrastandoBarra) irPelaBarra(y);
    });
    const soltar = (e) => {
      arrastandoBarra = false; barra.classList.remove("arrastando");
      try { barra.releasePointerCapture(e.pointerId); } catch (x) {}
    };
    barra.addEventListener("pointerup", soltar);
    barra.addEventListener("pointercancel", soltar);
    barra.addEventListener("pointerleave", () => { if (!arrastandoBarra) balao.classList.remove("ver"); });
  }

  // ------------------------------------------------------------------ seleção

  function avisarSelecao() {
    conteudo.classList.toggle("selecionando", sel.size > 0);
    for (const m of meses) {
      if (!m.tiles) continue;
      for (const [i, el] of m.tiles) el.classList.toggle("marcada", sel.has(m.itens[i][ID]));
      atualizarDias(m);
    }
    for (const f of ouvintesSelecao) f(sel.size);
    op.aoMudarSelecao && op.aoMudarSelecao(sel.size);
  }

  function atualizarDias(m) {
    if (!m.el || !m.dias) return;
    m.el.querySelectorAll(".dia .marcar").forEach(b => {
      const d = m.dias[+b.dataset.dia];
      let todos = true;
      for (let i = d.ini; i < d.fim && todos; i++) todos = sel.has(m.itens[i][ID]);
      b.classList.toggle("sim", todos);
    });
  }

  async function alternar(chave, i, comShift) {
    const m = porChave.get(chave);
    const id = m.itens[i][ID];
    if (comShift && ultimoClicado && porChave.has(ultimoClicado.chave)) {
      await selecionarIntervalo(ultimoClicado, { chave, i });
    } else if (sel.has(id)) sel.delete(id);
    else sel.add(id);
    ultimoClicado = { chave, i };
    avisarSelecao();
  }

  async function selecionarIntervalo(a, b) {
    let ia = indiceDe(a.chave), ib = indiceDe(b.chave);
    if (ia > ib || (ia === ib && a.i > b.i)) { [a, b] = [b, a]; [ia, ib] = [ib, ia]; }
    const lista = meses.slice(ia, ib + 1);
    await carregarEmLotes(lista);
    lista.forEach((m, k) => {
      const ini = k === 0 ? a.i : 0, fim = k === lista.length - 1 ? b.i : m.itens.length - 1;
      for (let i = ini; i <= fim; i++) sel.add(m.itens[i][ID]);
    });
  }

  async function carregarEmLotes(lista) {
    for (let k = 0; k < lista.length; k += 24) await carregar(lista.slice(k, k + 24));
  }

  function alternarDia(chave, k) {
    const m = porChave.get(chave), d = m.dias[k];
    let todos = true;
    for (let i = d.ini; i < d.fim && todos; i++) todos = sel.has(m.itens[i][ID]);
    for (let i = d.ini; i < d.fim; i++) { if (todos) sel.delete(m.itens[i][ID]); else sel.add(m.itens[i][ID]); }
    ultimoClicado = { chave, i: d.ini };
    avisarSelecao();
  }

  async function selecionarTudo() {
    const total = meses.reduce((s, m) => s + m.n, 0);
    if (total > 2000) avisar(`Selecionando ${total.toLocaleString("pt-BR")} itens…`);
    await carregarEmLotes(meses);
    for (const m of meses) for (const it of m.itens || []) sel.add(it[ID]);
    avisarSelecao();
  }

  function limparSelecao() { sel.clear(); ultimoClicado = null; avisarSelecao(); }

  // ------------------------------------------------------------------ prévia de vídeo ao passar o mouse

  let sobMouse = null, previaTimer = null, previa = null, previaPasso = null;

  // v0.20.0: os quadros do vídeo inteiro, um atrás do outro, com uma barrinha por quadro. false = este vídeo ainda não tem.
  async function previaDeQuadros(t, id) {
    const q = await api(`/api/midias/${id}/quadros`).catch(() => null);
    if (sobMouse !== t || !t.isConnected) return true;
    if (!q || !q.quantos) return false;
    const url = `/api/midias/${id}/quadros?folha=true`, img = new Image();
    img.src = url;
    try { await img.decode(); } catch (e) { return false; }
    if (sobMouse !== t || !t.isConnected) return true;
    const d = document.createElement("div"), linhas = Math.ceil(q.quantos / q.colunas);
    d.className = "previa-quadros";
    d.innerHTML = `<div class="quadro-video"></div><div class="passos">${"<i></i>".repeat(q.quantos)}</div>`;
    const quadro = d.firstChild, passos = [...d.lastChild.children];
    // Cada quadro preenche a miniatura sem esticar, cortando as sobras como ela.
    const L = t.clientWidth, A = t.clientHeight, w = img.naturalWidth / q.colunas, h = img.naturalHeight / linhas, e = Math.max(L / w, A / h);
    quadro.style.cssText = `width:${w * e}px;height:${h * e}px;left:${(L - w * e) / 2}px;top:${(A - h * e) / 2}px;background-image:url("${url}");background-size:${w * e * q.colunas}px ${h * e * linhas}px`;
    let k = -1;
    const passo = () => {
      k = (k + 1) % q.quantos;
      quadro.style.backgroundPosition = `${-(k % q.colunas) * w * e}px ${-Math.floor(k / q.colunas) * h * e}px`;
      passos.forEach((p, n) => p.classList.toggle("feito", n <= k));
    };
    passo();
    t.appendChild(d); previa = d;
    previaPasso = setInterval(passo, q.quantos > 12 ? 550 : 750);
    return true;
  }

  function pararPrevia() {
    clearTimeout(previaTimer);
    clearInterval(previaPasso);
    if (previa) {
      if (previa.load) { previa.removeAttribute("src"); previa.load(); }   // solta a conexão com o app na hora
      previa.remove(); previa = null;
    }
  }

  function entrouNaMiniatura(t) {
    if (t === sobMouse) return;
    pararPrevia();
    sobMouse = t;
    // Cresce para dentro da tela: a da beirada cresce a partir da beirada (não fica cortada).
    const x = t.offsetLeft, w = t.offsetWidth, W = conteudo.clientWidth;
    t.style.transformOrigin = `${x < PAD_ESQ + 12 ? "12%" : x + w > W - PAD_DIR + 40 ? "88%" : "50%"} 50%`;
    const m = porChave.get(t.closest(".mes").dataset.k);
    const it = m && m.itens && m.itens[+t.dataset.i];
    if (!it || !it[VIDEO]) return;
    // espera um instante: passar o mouse por cima de passagem não começa a tocar nada
    previaTimer = setTimeout(async () => {
      if (sobMouse !== t || !t.isConnected) return;
      if (await previaDeQuadros(t, it[ID])) return;
      if (sobMouse !== t || !t.isConnected) return;
      const v = document.createElement("video");
      v.className = "previa"; v.muted = true; v.loop = true; v.playsInline = true; v.autoplay = true;
      v.oncanplay = () => { v.classList.add("ok"); v.play().catch(() => {}); };
      v.onerror = () => { if (previa === v) previa = null; v.remove(); };
      v.src = `/api/midias/${it[ID]}/previa-video`;
      t.appendChild(v);
      previa = v;
    }, 300);
  }

  function saiuDaMiniatura(t, para) {
    if (t !== sobMouse || (para && t.contains(para))) return;
    pararPrevia();
    sobMouse = null;
  }

  // ------------------------------------------------------------------ zoom da grade

  function mudarZoom(delta) {
    const novo = Math.min(Math.max(nivel + delta, 0), ALTURAS.length - 1);
    if (novo === nivel) return;
    const a = ancora();
    nivel = novo; Prefs.gravar("zoom", nivel);
    recalcular(); voltarAncora(a, true); pedirDesenho();
    op.aoMudarZoom && op.aoMudarZoom(nivel, ALTURAS.length - 1);
  }

  function medir() {
    if (!rolagem || rolagem.clientWidth === 0) return;   // escondida: não refaz nada (senão perde o lugar)
    const novaLargura = Math.max(rolagem.clientWidth - PAD_ESQ - PAD_DIR, 200);
    alturaTela = rolagem.clientHeight;
    barraSuja = true;
    if (novaLargura !== largura) {
      const a = largura ? ancora() : null;
      largura = novaLargura;
      recalcular(); voltarAncora(a, true);
    }
    pedirDesenho();
  }

  // ------------------------------------------------------------------ para o visualizador

  function item(chave, i) {
    const m = porChave.get(chave);
    return m && m.itens ? m.itens[i] : null;
  }

  async function vizinho(chave, i, passo) {
    let mi = indiceDe(chave);
    if (mi < 0) return null;
    let m = meses[mi], j = i + passo;
    if (j < 0) { if (mi === 0) return null; m = meses[mi - 1]; await carregar([m]); j = m.itens ? m.itens.length - 1 : -1; }
    else if (j >= (m.itens ? m.itens.length : m.n)) { if (mi === meses.length - 1) return null; m = meses[mi + 1]; await carregar([m]); j = 0; }
    return m.itens && m.itens[j] ? { chave: m.chave, i: j } : null;
  }

  // Ao fechar o visualizador, deixa a foto vista na tela (como o Google Fotos).
  function revelar(chave, i) {
    const m = porChave.get(chave);
    if (!m || !m.pos) return;
    const y = m.y + m.pos[i * 4 + 1], h = m.pos[i * 4 + 3];
    if (y < rolagem.scrollTop || y + h > rolagem.scrollTop + alturaTela) rolagem.scrollTop = y - alturaTela / 3;
  }

  // ------------------------------------------------------------------ início

  function iniciar() {
    ({ rolagem, conteudo, barra, balao } = op);
    rolagem.addEventListener("scroll", () => {
      pedirDesenho();
      if (sobMouse) { pararPrevia(); sobMouse = null; }
      if (!arrastandoBarra && meses.length) {
        const y = posicionarIndicador(), m = mesEm(rolagem.scrollTop);
        if (m) mostrarBalao(y, nomeMes(m.chave));
      }
    }, { passive: true });
    rolagem.addEventListener("wheel", (e) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      mudarZoom(e.deltaY < 0 ? 1 : -1);
    }, { passive: false });
    if (op.fonte === "lixeira" || op.fonte === "trancada:lixeira") relogioLixeira = setInterval(atualizarDiasLixeira, 60000);   // vira o dia sozinho
    observador = new ResizeObserver(medir);
    observador.observe(rolagem);
    ligarBarra();

    conteudo.addEventListener("pointerover", (e) => {
      const t = e.target.closest(".t");
      if (t && e.pointerType !== "touch") entrouNaMiniatura(t);
    });
    conteudo.addEventListener("pointerout", (e) => {
      const t = e.target.closest(".t");
      if (t) saiuDaMiniatura(t, e.relatedTarget);
    });
    conteudo.addEventListener("click", (e) => {
      const marcarDia = e.target.closest(".dia .marcar");
      if (marcarDia) { alternarDia(marcarDia.closest(".mes").dataset.k, +marcarDia.dataset.dia); return; }
      const t = e.target.closest(".t");
      if (!t) return;
      const chave = t.closest(".mes").dataset.k, i = +t.dataset.i;
      if (op.modoEscolha || e.target.closest(".sel") || sel.size > 0 || e.shiftKey || e.ctrlKey) alternar(chave, i, e.shiftKey);
      else { pararPrevia(); op.aoAbrir && op.aoAbrir(chave, i); }
    });
    op.aoMudarZoom && op.aoMudarZoom(nivel, ALTURAS.length - 1);
    medir();
    return abrirPrevia().catch(() => {}).then(() => carregarMeses());
  }

  // Depois de favoritar, arquivar, mandar para a lixeira...: tudo é pedido de novo, sem perder o lugar.
  function recarregar() {
    for (const m of meses) if (m.itens) m.desatualizado = true;
    assinatura = "";
    return carregarMeses().catch(() => false).then(() => pedirDesenho());
  }

  // Onde está a mídia (só nos meses já carregados).
  function localizar(id) {
    for (const m of meses) {
      if (!m.itens) continue;
      const i = m.itens.findIndex(it => it[ID] === id);
      if (i >= 0) return { chave: m.chave, i };
    }
    return null;
  }

  // Todas as selecionadas (que estão carregadas) são favoritas? Decide entre "Favoritar" e "Desfavoritar".
  function selecaoFavorita() {
    if (!sel.size) return false;
    let achadas = 0;
    for (const m of meses) for (const it of m.itens || []) {
      if (!sel.has(it[ID])) continue;
      if (!(it[MARCAS] & MARCA.FAV)) return false;
      achadas++;
    }
    return achadas > 0;
  }

  // A tela foi escondida (display: none zera a rolagem): volta ao ponto onde estava.
  function voltarLugar() {
    if (lugar && rolagem && rolagem.clientWidth) voltarAncora(lugar);
  }

  function destruir() {
    pararPrevia();
    clearInterval(relogioLixeira);
    if (observador) observador.disconnect();
  }

  // Instância de classe (não um objeto simples) para o Svelte não embrulhar num Proxy:
  // assim "app.grade === esta grade" funciona.
  return Object.assign(new Linha(), {
    iniciar, medir, mudarZoom, selecionarTudo, limparSelecao, item, vizinho, revelar, recarregar, localizar,
    selecaoFavorita, destruir, voltarLugar,
    atualizar: () => carregarMeses().catch(() => false),
    ids: () => [...sel],
    temSelecao: () => sel.size > 0,
    aoMudarSelecao: (f) => ouvintesSelecao.push(f),
    // Nunca tira o cursor de quem está escrevendo (a caixa de busca continuava na tela, mas as teclas não chegavam nela).
    focar: () => rolagem && !/^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || "") && rolagem.focus({ preventScroll: true }),
    vazia: () => meses.length === 0,
    // para testes e diagnóstico
    _estado: () => ({ meses: meses.length, carregados: meses.filter(m => m.itens).length, alturaTotal,
                      miniaturasNaPagina: document.querySelectorAll("#conteudo .t").length }),
    MARCA, IDX: { ID, DATA, LARG, ALT, VIDEO, DUR, COR, MARCAS },
  });
}

class Linha {}

export const IDX = { ID: 0, DATA: 1, LARG: 2, ALT: 3, VIDEO: 4, DUR: 5, COR: 6, MARCAS: 7 };
export const MARCA = { LIVE: 1, PILHA: 2, FAV: 4, SEM_MINI: 8 };
