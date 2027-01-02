// v0.20.0: melhora a imagem do vídeo enquanto ele toca. Nitidez, luz e cor, na placa de vídeo (WebGL), sem criar arquivo.
// Não inventa detalhe: só realça o que já está lá. A luz é medida duas vezes por segundo e muda devagar, para não piscar.
const VERTICE = `attribute vec2 p; varying vec2 uv; void main(){ uv = vec2(p.x * .5 + .5, .5 - p.y * .5); gl_Position = vec4(p, 0., 1.); }`;
const COR = `precision mediump float; varying vec2 uv; uniform sampler2D t; uniform vec2 px; uniform float preto, branco, gama, forca, cor;
void main(){
  vec3 c = texture2D(t, uv).rgb;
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

// Devolve parar(), ou null se este PC não desenha com WebGL.
export function melhorarImagem(video) {
  const tela = document.createElement("canvas");
  tela.className = "imagem-melhor";
  const gl = tela.getContext("webgl", { alpha: false, antialias: false, powerPreference: "low-power" });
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
  const u = (n) => gl.getUniformLocation(prog, n), U = { px: u("px"), preto: u("preto"), branco: u("branco"), gama: u("gama"), forca: u("forca"), cor: u("cor") };
  const pequena = document.createElement("canvas"); pequena.width = 48; pequena.height = 27;
  const lapis = pequena.getContext("2d", { willReadFrequently: true });
  let luz = null, medida = 0, vivo = true, pedido = 0;
  const pedir = () => { pedido = video.requestVideoFrameCallback ? video.requestVideoFrameCallback(desenhar) : requestAnimationFrame(desenhar); };
  function desenhar() {
    if (!vivo) return;
    const w = video.videoWidth, h = video.videoHeight;
    if (w && video.readyState >= 2) {
      try {
        if (tela.width !== w || tela.height !== h) { tela.width = w; tela.height = h; gl.viewport(0, 0, w, h); }
        const agora = performance.now();
        if (agora - medida > 500) {
          medida = agora;
          lapis.drawImage(video, 0, 0, 48, 27);
          const nova = medirLuz(lapis.getImageData(0, 0, 48, 27).data);
          luz = luz ? Object.fromEntries(Object.keys(nova).map((k) => [k, luz[k] + (nova[k] - luz[k]) * .2])) : nova;
        }
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, video);
        gl.uniform2f(U.px, 1 / w, 1 / h);
        gl.uniform1f(U.preto, luz.preto); gl.uniform1f(U.branco, luz.branco); gl.uniform1f(U.gama, luz.gama);
        gl.uniform1f(U.forca, 1.1); gl.uniform1f(U.cor, 1.12);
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
