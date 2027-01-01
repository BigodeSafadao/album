// v0.17.0: a foto "voa" da miniatura até a tela cheia, e volta para o lugar dela ao fechar.
import { Prefs } from "./util.js";

const CURVA = "cubic-bezier(.22,.8,.24,1)";
export const TEMPO = 300;
let noAr = null;                   // { limpar } do voo de agora: o seguinte toma o lugar dele

export const semAnimacao = () => Prefs.ler("animacao.menos", false) || matchMedia("(prefers-reduced-motion: reduce)").matches;
export function aplicarAnimacao() { document.documentElement.dataset.animacao = Prefs.ler("animacao.menos", false) ? "menos" : "toda"; }

// Onde está a miniatura desta foto agora? null: não está à vista (aí a tela só esmaece).
export function miniaturaNaTela(id) {
  const parte = `/api/midias/${id}/miniatura`;
  for (const el of document.querySelectorAll(`main img[src*="${parte}"], main [style*="${parte}"]`)) {
    const r = el.getBoundingClientRect();
    if (r.width > 20 && r.height > 20 && r.bottom > 70 && r.top < innerHeight - 6 && r.right > 0 && r.left < innerWidth)
      return { el: el.closest(".t") || el, x: r.left, y: r.top, w: r.width, h: r.height, nw: el.naturalWidth || 0, nh: el.naturalHeight || 0 };
  }
  return null;
}

const retangulo = (r) => ({ x: r.left ?? r.x, y: r.top ?? r.y, w: r.width ?? r.w, h: r.height ?? r.h });

// A imagem inteira em "cheia" ↔ recortada como a miniatura em "mini". Só usa transform e clip-path, que não travam.
function quadros(cheia, mini) {
  const s = Math.max(mini.w / cheia.w, mini.h / cheia.h);
  const cx = Math.max(0, (cheia.w - mini.w / s) / 2), cy = Math.max(0, (cheia.h - mini.h / s) / 2);
  const x = mini.x + mini.w / 2 - cheia.x - (cheia.w * s) / 2, y = mini.y + mini.h / 2 - cheia.y - (cheia.h * s) / 2;
  return [
    { transform: `translate(${x}px, ${y}px) scale(${s})`, clipPath: `inset(${cy}px ${cx}px round ${4 / s}px)` },
    { transform: "translate(0, 0) scale(1)", clipPath: "inset(0px 0px round 0px)" },
  ];
}

function criar(src, cheia) {
  const img = new Image();
  img.src = src; img.alt = ""; img.className = "voo";
  img.style.cssText = `left:${cheia.x}px;top:${cheia.y}px;width:${cheia.w}px;height:${cheia.h}px`;
  document.body.appendChild(img);
  return img;
}

// Da miniatura até a tela cheia. Termina quando pousa.
export async function decolar(src, cheiaDom, mini) {
  noAr && noAr.limpar();
  const cheia = retangulo(cheiaDom), img = criar(src, cheia);
  const limpar = () => { img.remove(); mini.el.style.visibility = ""; if (noAr === voo) noAr = null; };
  const voo = (noAr = { limpar });
  mini.el.style.visibility = "hidden";
  try { await img.animate(quadros(cheia, mini), { duration: TEMPO, easing: CURVA }).finished; } catch (e) {}
  return limpar;                   // quem chamou mostra a foto de verdade e só então tira esta
}

// Da tela cheia de volta para a miniatura. Chamar ANTES de fechar o visualizador; ele já pode sumir em seguida.
export function pousar(src, cheiaDom, id) {
  noAr && noAr.limpar();
  const veu = document.createElement("div");
  veu.className = "veu-voo";
  document.body.appendChild(veu);
  const cheia = cheiaDom && retangulo(cheiaDom);
  const img = cheia && cheia.w > 10 ? criar(src, cheia) : null;
  let mini = null;
  const limpar = () => { veu.remove(); img && img.remove(); if (mini) mini.el.style.visibility = ""; if (noAr === voo) noAr = null; };
  const voo = (noAr = { limpar });
  // Dois quadros: a grade rola até a foto e desenha a miniatura.
  requestAnimationFrame(() => requestAnimationFrame(async () => {
    if (noAr !== voo) return;
    mini = miniaturaNaTela(id);
    veu.animate([{ opacity: 1 }, { opacity: 0 }], { duration: TEMPO, easing: "ease-out", fill: "forwards" });
    let a;
    if (img && mini) {
      mini.el.style.visibility = "hidden";
      a = img.animate(quadros(cheia, mini).reverse(), { duration: TEMPO, easing: CURVA, fill: "forwards" });
    } else if (img) a = img.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "scale(.94)" }], { duration: 200, easing: "ease-out", fill: "forwards" });
    try { await (a || veu.getAnimations()[0]).finished; } catch (e) {}
    limpar();
  }));
}
