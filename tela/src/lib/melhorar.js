// v0.20.0: melhora a imagem do vídeo enquanto ele toca. Nitidez, luz e cor, na placa de vídeo (WebGL), sem criar arquivo.
// Não inventa detalhe: só realça o que já está lá. A luz é medida duas vezes por segundo e muda devagar, para não piscar.
// v0.20.1: desenha no tamanho da tela. Vídeo menor que ela é ampliado com uma curva suave (Catmull-Rom), em vez do borrão do navegador.
const VERTICE = `attribute vec2 p; varying vec2 uv; void main(){ uv = vec2(p.x * .5 + .5, .5 - p.y * .5); gl_Position = vec4(p, 0., 1.); }`;
const COR = `precision highp float; varying vec2 uv; uniform sampler2D t; uniform vec2 px; uniform float preto, branco, gama, forca, cor, ampliar;
vec3 suave(vec2 p){
  vec2 tam = 1. / px, pos = p * tam, c = floor(pos - .5) + .5, f = pos - c;
  vec2 w0 = f * (-.5 + f * (1. - .5 * f)), w1 = 1. + f * f * (-2.5 + 1.5 * f), w2 = f * (.5 + f * (2. - 1.5 * f)), w3 = f * f * (-.5 + .5 * f);
  vec2 w12 = w1 + w2, a = (c - 1.) * px, b = (c + w2 / w12) * px, d = (c + 2.) * px;
  vec3 s = texture2D(t, vec2(b.x, a.y)).rgb * w12.x * w0.y + texture2D(t, vec2(a.x, b.y)).rgb * w0.x * w12.y + texture2D(t, b).rgb * w12.x * w12.y
         + texture2D(t, vec2(d.x, b.y)).rgb * w3.x * w12.y + texture2D(t, vec2(b.x, d.y)).rgb * w12.x * w3.y;
  return s / (w12.x * w0.y + w0.x * w12.y + w12.x * w12.y + w3.x * w12.y + w12.x * w3.y);
}
void main(){
  vec3 c = ampliar > .5 ? clamp(suave(uv), 0., 1.) : texture2D(t, uv).rgb;
  vec3 v = (texture2D(t, uv + vec2(px.x, 0.)).rgb + texture2D(t, uv - vec2(px.x, 0.)).rgb + texture2D(t, uv + vec2(0., px.y)).rgb + texture2D(t, uv - vec2(0., px.y)).rgb) * .25;
  vec3 d = c - v;
  // Diferença minúscula é granulado, não detalhe: fica de fora. Borda forte também não exagera (senão aparece um halo).
  float m = max(max(abs(d.r), abs(d.g)), abs(d.b));
  c += clamp(d * forca * smoothstep(.008, .03, m), -.12, .12);
  c = pow(clamp((c - preto) / (branco - preto), 0., 1.), vec3(gama));
  float l = dot(c, vec3(.299, .587, .114));
  gl_FragColor = vec4(clamp(mix(vec3(l), c, cor), 0., 1.), 1.);
}`;

// Quanto abrir de luz a partir de uma amostra pequena (RGBA). Devolve { preto, branco, gama }.
export function medirLuz(dados) {
  const l = [];
  for (let i = 0; i < dados.length; i += 4) l.push((dados[i] * .299 + dados[i + 1] * .587 + dados[i + 2] * .114) / 255);
  l.sort((a, b) => a - b);
  const em = (q) => l[Math.min(l.length - 1, Math.floor(q * l.length))], media = l.reduce((a, b) => a + b, 0) / l.length;
  if (em(.98) < .06) return { preto: 0, branco: 1, gama: 1 };            // tela preta: não mexe
  const preto = Math.min(.07, em(.02)), branco = Math.max(.72, Math.min(1, em(.98) + .03));
  return { preto, branco, gama: media < .42 ? Math.max(.72, 1 - (.42 - media) * .9) : 1 };
}

// Onde a imagem do vídeo fica dentro da caixa dele: inteira (com faixas) ou preenchendo (cortando as sobras).
export function lugarDaImagem(video, preencher = false) {
  const L = video.clientWidth, A = video.clientHeight, w = video.videoWidth || 16, h = video.videoHeight || 9;
  const e = (preencher ? Math.max : Math.min)(L / w, A / h);
  return { escala: e, x: (L - w * e) / 2, y: (A - h * e) / 2, w: w * e, h: h * e };
}

// so: "nitidez" só amplia e realça (é o que acontece sozinho com vídeo menor que a tela); "tudo" também abre a luz e a cor.
// Devolve parar(), ou null se este PC não desenha com WebGL.
export function melhorarImagem(video, { so = "tudo", preencher = () => false, aoDesistir } = {}) {
  const tela = document.createElement("canvas");
  tela.className = "imagem-melhor";
  const gl = tela.getContext("webgl", { alpha: true, antialias: false, powerPreference: "low-power" });
  if (!gl) return null;
  const prog = gl.createProgram();
  for (const [tipo, fonte] of [[gl.VERTEX_SHADER, VERTICE], [gl.FRAGMENT_SHADER, COR]]) {
    const s = gl.createShader(tipo); gl.shaderSource(s, fonte); gl.compileShader(s); gl.attachShader(prog, s);
  }
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return null;
  gl.useProgram(prog);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const p = gl.getAttribLocation(prog, "p"); gl.enableVertexAttribArray(p); gl.vertexAttribPointer(p, 2, gl.FLOAT, false, 0, 0);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  for (const [k, v] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  const u = (n) => gl.getUniformLocation(prog, n), U = { px: u("px"), preto: u("preto"), branco: u("branco"), gama: u("gama"), forca: u("forca"), cor: u("cor"), ampliar: u("ampliar") };
  const pequena = document.createElement("canvas"); pequena.width = 48; pequena.height = 27;
  const lapis = pequena.getContext("2d", { willReadFrequently: true });
  let luz = null, medida = 0, vivo = true, pedido = 0, conta = null;
  const NEUTRA = { preto: 0, branco: 1, gama: 1 };
  const pedir = () => { pedido = video.requestVideoFrameCallback ? video.requestVideoFrameCallback(desenhar) : requestAnimationFrame(desenhar); };
  function desenhar() {
    if (!vivo) return;
    const w = video.videoWidth, h = video.videoHeight;
    if (w && video.readyState >= 2) {
      try {
        const dpr = Math.min(2, window.devicePixelRatio || 1), L = Math.round(video.clientWidth * dpr), A = Math.round(video.clientHeight * dpr), r = lugarDaImagem(video, preencher());
        if (!L || !A) return pedir();
        if (tela.width !== L || tela.height !== A) { tela.width = L; tela.height = A; }
        const agora = performance.now();
        if (so === "nitidez") {
          luz = NEUTRA;
          // Por conta própria, só se sobrar placa: perdeu muito quadro, sai de cena e deixa o vídeo liso.
          const q = video.getVideoPlaybackQuality && video.getVideoPlaybackQuality();
          if (q && (!conta || agora - conta.t > 4000)) {
            const n = conta ? q.totalVideoFrames - conta.n : 0;
            if (n > 40 && (q.droppedVideoFrames - conta.d) / n > .2) { parar(); return aoDesistir && aoDesistir(); }
            conta = { t: agora, n: q.totalVideoFrames, d: q.droppedVideoFrames };
          }
        } else if (agora - medida > 500) {
          medida = agora;
          lapis.drawImage(video, 0, 0, 48, 27);
          const nova = medirLuz(lapis.getImageData(0, 0, 48, 27).data);
          luz = luz ? Object.fromEntries(Object.keys(nova).map((k) => [k, luz[k] + (nova[k] - luz[k]) * .2])) : nova;
        }
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, video);
        gl.uniform2f(U.px, 1 / w, 1 / h);
        gl.uniform1f(U.preto, luz.preto); gl.uniform1f(U.branco, luz.branco); gl.uniform1f(U.gama, luz.gama);
        const aumenta = r.escala * dpr > 1.02;
        gl.uniform1f(U.ampliar, aumenta ? 1 : 0); gl.uniform1f(U.forca, so === "nitidez" ? .8 : 1.1); gl.uniform1f(U.cor, so === "nitidez" ? 1 : 1.12);
        gl.viewport(Math.round(r.x * dpr), Math.round(A - (r.y + r.h) * dpr), Math.round(r.w * dpr), Math.round(r.h * dpr));
        gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        tela.classList.add("ok");
      } catch (e) { return parar(); }
    }
    pedir();
  }
  // Por cima do vídeo, exatamente do tamanho dele; os cliques passam direto.
  const encaixar = () => { tela.style.cssText = `left:${video.offsetLeft}px;top:${video.offsetTop}px;width:${video.offsetWidth}px;height:${video.offsetHeight}px`; };
  const olho = new ResizeObserver(encaixar);
  olho.observe(video); olho.observe(video.parentElement);
  video.after(tela); encaixar(); desenhar();
  function parar() {
    if (!vivo) return;
    vivo = false;
    if (video.cancelVideoFrameCallback) video.cancelVideoFrameCallback(pedido); else cancelAnimationFrame(pedido);
    olho.disconnect(); tela.remove();
    const solta = gl.getExtension("WEBGL_lose_context"); if (solta) solta.loseContext();
  }
  return parar;
}

// As faixas que sobram em volta (vídeo em pé, por exemplo) ganham a própria imagem do vídeo, bem borrada e escura. Devolve parar().
export function fundoDoVideo(video) {
  const fundo = document.createElement("canvas"), l = fundo.getContext("2d");
  fundo.width = 32; fundo.height = 18; fundo.className = "fundo-video";
  video.before(fundo);
  let primeira = true;
  const pintar = () => {
    const r = video.videoWidth ? lugarDaImagem(video) : null, sobra = !!r && (r.x > 8 || r.y > 8);
    fundo.classList.toggle("ok", sobra);
    if (!sobra || video.readyState < 2 || (video.paused && !primeira)) return;
    // O meio do vídeo, cobrindo a tela toda. Mistura aos poucos: a luz muda sem piscar.
    const w = video.videoWidth, h = video.videoHeight, e = Math.max(32 / w, 18 / h);
    l.globalAlpha = primeira ? 1 : .3;
    try { l.drawImage(video, (32 - w * e) / 2, (18 - h * e) / 2, w * e, h * e); primeira = false; } catch (x) {}
  };
  const relogio = setInterval(pintar, 160);
  return () => { clearInterval(relogio); fundo.remove(); };
}
