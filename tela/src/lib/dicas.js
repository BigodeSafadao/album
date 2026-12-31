// Dicas dos botões (o texto ao parar o mouse em cima), no estilo do Google, em vez da caixinha do Windows.
let balao = null, timer = null, alvo = null;

function esconder() {
  clearTimeout(timer);
  alvo = null;
  if (balao) balao.classList.remove("ver");
}

function mostrar(el, texto) {
  if (!balao) {
    balao = document.createElement("div");
    balao.className = "dica";
    document.body.appendChild(balao);
  }
  balao.textContent = texto;
  const r = el.getBoundingClientRect();
  balao.style.left = "0px"; balao.style.top = "0px";
  balao.classList.add("ver");
  const b = balao.getBoundingClientRect();
  let x = r.left + r.width / 2 - b.width / 2;
  x = Math.max(6, Math.min(x, innerWidth - b.width - 6));
  let y = r.bottom + 8;
  if (y + b.height > innerHeight - 6) y = r.top - b.height - 8;
  balao.style.left = x + "px"; balao.style.top = y + "px";
}

export function ligarDicas() {
  document.addEventListener("mouseover", (e) => {
    const el = e.target.closest && e.target.closest("button[title], a[title], button[data-dica], a[data-dica]");
    if (!el || el === alvo) return;
    if (el.hasAttribute("title")) {            // tira o title para o Windows não mostrar a caixinha dele
      el.dataset.dica = el.getAttribute("title");
      el.removeAttribute("title");
    }
    esconder();
    alvo = el;
    timer = setTimeout(() => { if (alvo === el && el.isConnected && el.dataset.dica) mostrar(el, el.dataset.dica); }, 350);
  });
  document.addEventListener("mouseout", (e) => {
    if (alvo && !alvo.contains(e.relatedTarget)) esconder();
  });
  document.addEventListener("mousedown", esconder, true);
  document.addEventListener("keydown", esconder, true);
  document.addEventListener("scroll", esconder, true);
}
