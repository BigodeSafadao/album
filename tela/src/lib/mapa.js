// O mapa (Leaflet + OpenStreetMap). Os quadros passam pelo app, que guarda os já vistos para quando não houver internet.
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { miniatura } from "./api.js";

const CREDITO = '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';

export function criarMapa(el, op = {}) {
  const mapa = L.map(el, { zoomControl: false, worldCopyJump: true, minZoom: 2, maxZoom: 19, ...op }).setView([-15, -52], 4);
  mapa.attributionControl.setPrefix(false);
  L.control.zoom({ position: "bottomright", zoomInTitle: "Aproximar", zoomOutTitle: "Afastar" }).addTo(mapa);
  L.tileLayer("/api/mapa/{z}/{x}/{y}.png", { maxZoom: 19, attribution: CREDITO, updateWhenIdle: true, keepBuffer: 1 }).addTo(mapa);
  return mapa;
}

// As fotos no mapa, juntas quando estão perto: um cartão com a foto mais nova e a quantidade.
export function camadaDeFotos(mapa, pontos, aoAbrir) {
  const grupo = L.layerGroup().addTo(mapa);
  const LADO = 76;
  function desenhar() {
    grupo.clearLayers();
    const z = mapa.getZoom(), celulas = new Map();
    const limites = mapa.getBounds().pad(0.3);
    for (const p of pontos) {
      if (!limites.contains([p[1], p[2]])) continue;
      const q = mapa.project([p[1], p[2]], z);
      const k = Math.floor(q.x / LADO) + ":" + Math.floor(q.y / LADO);
      let c = celulas.get(k);
      if (!c) celulas.set(k, (c = { fotos: [], x: 0, y: 0 }));
      c.fotos.push(p); c.x += q.x; c.y += q.y;
    }
    for (const c of celulas.values()) {
      const n = c.fotos.length;
      const icone = L.divIcon({ className: "pino-foto", iconSize: [60, 60], iconAnchor: [30, 66],
        html: `<img src="${miniatura(c.fotos[0][0])}" alt="" />${n > 1 ? `<b>${n > 999 ? "999+" : n}</b>` : ""}` });
      L.marker(mapa.unproject([c.x / n, c.y / n], z), { icon: icone, title: n === 1 ? "1 foto" : `${n} fotos`, riseOnHover: true })
        .on("click", () => {
          const b = L.latLngBounds(c.fotos.map((p) => [p[1], p[2]]));
          // Ainda dá para separar? Aproxima. Senão, abre as fotos.
          if (z < 17 && mapa.project(b.getNorthEast(), 18).distanceTo(mapa.project(b.getSouthWest(), 18)) > LADO * 1.5 && mapa.getBoundsZoom(b, false, L.point(80, 80)) > z) {
            mapa.fitBounds(b, { padding: [80, 80], maxZoom: 18 });
          } else aoAbrir(c.fotos, b);
        }).addTo(grupo);
    }
  }
  mapa.on("moveend zoomend", desenhar);
  desenhar();
  return { trocar: (novos) => { pontos = novos; desenhar(); }, tirar: () => { mapa.off("moveend zoomend", desenhar); grupo.remove(); } };
}

export function pinoDeEscolha(mapa) {
  const icone = L.divIcon({ className: "pino-escolha", iconSize: [30, 30], iconAnchor: [15, 30], html: "📍" });
  let m = null;
  return (lat, lon, ao) => {
    if (m) m.setLatLng([lat, lon]);
    else {
      m = L.marker([lat, lon], { icon: icone, draggable: true }).addTo(mapa);
      m.on("dragend", () => { const p = m.getLatLng().wrap(); ao && ao(p.lat, p.lng); });
    }
  };
}
