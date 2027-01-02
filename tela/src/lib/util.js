// Utilidades de texto e datas, em português.

export const tamanho = (b) => {
  if (b == null) return "—";
  const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return b.toLocaleString("pt-BR", { maximumFractionDigits: i >= 2 ? 1 : 0 }) + " " + u[i];
};

export const duracao = (ms) => {
  const s = Math.round((ms || 0) / 1000), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
};

export const numero = (n) => (n || 0).toLocaleString("pt-BR");

// Tempo que falta, do jeito que se fala: "menos de 1 min", "12 min", "1 h 20 min", "2 dias".
export function falta(segundos) {
  if (segundos == null) return "";
  const s = Math.max(0, Math.round(segundos));
  if (s < 60) return "menos de 1 min";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60), r = m % 60;
  if (h < 48) return r && h < 10 ? `${h} h ${r} min` : `${h} h`;
  return `${Math.round(h / 24)} dias`;
}

// Que horas fica pronto: "por volta de 22:15" (ou "amanhã por volta de 08:30").
export function prontoAs(segundos) {
  if (segundos == null || segundos < 60) return "";
  const d = new Date(Date.now() + segundos * 1000), hoje = new Date();
  const hora = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  const amanha = new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate() + 1);
  if (d.toDateString() === hoje.toDateString()) return `por volta de ${hora}`;
  if (d.toDateString() === amanha.toDateString()) return `amanhã por volta de ${hora}`;
  return `${d.toLocaleDateString("pt-BR", { day: "numeric", month: "short" })} por volta de ${hora}`;
}

export const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
export const MESES_CURTOS = ["jan.", "fev.", "mar.", "abr.", "mai.", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez."];
const DIAS_SEMANA = ["domingo", "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado"];
const DIAS_CURTOS = ["dom.", "seg.", "ter.", "qua.", "qui.", "sex.", "sáb."];

// "2023-05" -> "maio de 2023"; "" -> "Sem data"
export function nomeMes(chave, curto) {
  if (!chave) return "Sem data";
  const m = +chave.slice(5, 7) - 1, a = chave.slice(0, 4);
  return curto ? `${MESES_CURTOS[m]} ${a}` : `${MESES[m]} de ${a}`;
}

const diaLocal = (iso) => new Date(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));

// "2023-05-14" -> "dom., 14 de mai." (+ ano se não for o ano atual)
export function nomeDia(dia) {
  if (!dia) return "Sem data";
  const d = diaLocal(dia), hoje = new Date();
  const ontem = new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate() - 1);
  if (d.toDateString() === hoje.toDateString()) return "Hoje";
  if (d.toDateString() === ontem.toDateString()) return "Ontem";
  const ano = d.getFullYear() !== hoje.getFullYear() ? ` de ${d.getFullYear()}` : "";
  return `${DIAS_CURTOS[d.getDay()]}, ${d.getDate()} de ${MESES_CURTOS[d.getMonth()]}${ano}`;
}

// "2023-05-14T15:30:12" -> { dia: "domingo, 14 de maio de 2023", hora: "15:30" }
export function dataLonga(iso) {
  if (!iso) return { dia: "Sem data", hora: "" };
  const d = diaLocal(iso);
  return { dia: `${DIAS_SEMANA[d.getDay()]}, ${d.getDate()} de ${MESES[d.getMonth()]} de ${d.getFullYear()}`,
           hora: iso.length >= 16 ? iso.slice(11, 16) : "" };
}

// Período de um álbum: "mai. 2023" ou "mai. 2023 – jan. 2024"
export function periodo(inicio, fim) {
  if (!inicio) return "";
  const a = nomeMes(inicio.slice(0, 7), true), b = nomeMes((fim || inicio).slice(0, 7), true);
  return a === b ? a : `${a} – ${b}`;
}

// Por que o trabalho pesado está parado agora.
export const ESPERA = { video: "Esperando o vídeo terminar", varinha: "Aprimorando a sua foto", teste: "Testando o seu PC", jogo: "Parado por causa de outro programa" };

export const NOMES = {
  fase: { parado: "Tudo em dia", varrendo: "Procurando arquivos", processando: "Lendo fotos e vídeos", pausado: "Pausado",
          miniaturas: "Gerando miniaturas", videos: "Preparando vídeos", relendo: "Relendo informações das fotos",
          aguardando: "Dando a vez a outro programa", ia: "IA entendendo as fotos", rostos: "IA procurando rostos", texto: "IA lendo o texto das fotos",
          detalhes: "IA olhando os detalhes", de_perto: "IA procurando rostos de perto",
          reforco: "IA reforçada lendo as fotos", aprimorar: "Aprimorando as fotos", iguais: "Procurando fotos quase iguais", medindo_placa: "Testando a placa de vídeo nas IAs",
          quadros: "Olhando os vídeos por inteiro", quadros_reforco: "IA reforçada olhando os vídeos" },
  etapa: { varrendo: "Procurar arquivos", processando: "Ler informações", miniaturas: "Miniaturas", videos: "Preparar vídeos", ia: "IA", rostos: "Rostos", texto: "Texto", detalhes: "Detalhes", de_perto: "Rostos de perto", reforco: "IA reforçada", aprimorar: "Aprimorar", iguais: "Quase iguais" },
  origem: { camera: "Câmera", whatsapp: "WhatsApp", print: "Print de tela", internet: "Internet", editada: "Editada", desconhecida: "Desconhecida" },
  origem_data: { exif: "dentro da foto", video: "dentro do vídeo", nome_arquivo: "nome do arquivo", arquivo: "data do arquivo", manual: "você", desconhecida: "—" },
  status: { erro: "Erro", ausente: "Sumiu do HD", nao_abre: "Não abre" },
  tipo: { foto: "Foto", video: "Vídeo" },
};

// Preferências da tela (tamanho das fotos, painel de informações...). Nunca quebra.
export const Prefs = {
  ler(chave, padrao) { try { const v = localStorage.getItem("appfotos." + chave); return v == null ? padrao : JSON.parse(v); } catch (e) { return padrao; } },
  gravar(chave, valor) { try { localStorage.setItem("appfotos." + chave, JSON.stringify(valor)); } catch (e) {} },
};

// Teclas digitadas num campo de texto não são atalhos.
export const digitando = (e) => /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;
