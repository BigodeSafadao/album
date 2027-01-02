<script>
  import { app } from "../lib/estado.svelte.js";
</script>

<div class="modal-fundo" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.ajuda = false; }}>
  <div class="modal" style="width:min(580px,92vw)" role="dialog" aria-modal="true">
    <div class="m-cab"><h3>Atalhos do teclado</h3></div>
    <div class="atalhos">
      <h4>Linha do tempo</h4>
      <kbd>Clique no ✓</kbd><span>Selecionar (depois, clicar em qualquer foto seleciona)</span>
      <kbd>Shift + clique</kbd><span>Selecionar tudo entre duas fotos</span>
      <kbd>Ctrl + A</kbd><span>Selecionar tudo</span>
      <kbd>Esc</kbd><span>Cancelar seleção</span>
      <kbd>Ctrl + / Ctrl −</kbd><span>Fotos maiores / menores (ou Ctrl + rodinha)</span>
      <kbd>Page Up / Page Down · Home / End</kbd><span>Rolar uma tela · ir para a mais nova / mais antiga</span>
      <h4>Com fotos selecionadas ou uma foto aberta</h4>
      <kbd>F</kbd><span>Favoritar / desfavoritar</span>
      <kbd>Delete</kbd><span>Mandar para a lixeira (na Lixeira: excluir para sempre, com confirmação)</span>
      <kbd>Shift + A</kbd><span>Arquivar / desarquivar</span>
      <kbd>Shift + D</kbd><span>Baixar</span>
      <h4>Foto aberta</h4>
      <kbd>← →</kbd><span>Anterior / próxima</span>
      <kbd>Esc</kbd><span>Voltar (ou sair do zoom)</span>
      <kbd>Q</kbd><span>Aprimorar com IA · trocar entre a original e a aprimorada</span>
      <kbd>E</kbd><span>Editar a foto (numa cópia)</span>
      <kbd>I</kbd><span>Mostrar/esconder informações</span>
      <kbd>+ − 0</kbd><span>Zoom (ou rodinha, ou duplo clique)</span>
      <kbd>Espaço</kbd><span>Tocar/pausar vídeo · tocar Live Photo</span>
      <h4>Apresentação de slides</h4>
      <kbd>Espaço</kbd><span>Pausar / continuar</span>
      <kbd>← / →</kbd><span>Foto anterior / próxima (ou clique no lado esquerdo / direito da foto)</span>
      <kbd>M</kbd><span>Ligar / desligar a música</span>
      <kbd>F</kbd><span>Tela cheia</span>
      <h4>Vídeo preparado na hora (MKV, HEVC, AVI…)</h4>
      <kbd>J / L</kbd><span>Voltar / avançar 10 segundos</span>
      <kbd>Z</kbd><span>Preencher a tela com o vídeo, cortando as sobras</span>
      <kbd>Q</kbd><span>Melhorar a imagem do vídeo (nitidez, luz e cor)</span>
      <kbd>C</kbd><span>Ligar/desligar legendas</span>
      <kbd>M</kbd><span>Sem som / com som</span>
      <kbd>Enter</kbd><span>Tela cheia (ou duplo clique no vídeo)</span>
      <h4>Geral</h4>
      <kbd>?</kbd><span>Esta ajuda</span>
    </div>
    <div class="m-rodape"><button class="btn" onclick={() => (app.ajuda = false)}>Entendi</button></div>
  </div>
</div>
