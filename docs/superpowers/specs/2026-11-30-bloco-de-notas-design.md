# Bloco de notas no painel — design curto (aprovado 2026-11-30)

**Por quê:** lembretes para si mesmo e mensagens longas escritas aos poucos, sempre à vista, sem copiar e colar em outro lugar.

**Objetivos**
- Terceiro espaço no painel do Claude, abaixo da área do item: fila / item / notas.
- Divisórias arrastáveis entre os três (hoje fila e item têm proporção fixa); tamanhos lembrados ao reabrir.
- Um único texto livre, salvo sozinho enquanto digita (sem botão salvar) e ao fechar.
- Visual "terminal v1": fundo preto, letra verde monoespaçada, cursor bloco piscando.

**Não-objetivos:** várias notas com títulos; sincronizar com Notion/Google (fica para depois); mandar o texto ao Claude ou ao WhatsApp.

**Anti-objetivos:** perder texto ao fechar/travar; o bloco influenciar a triagem ou o envio.

**Restrições**
- Arquivo `notas.txt` na pasta de dados do app, permissão 0600, gravação atômica (tmp + replace).
- Tamanhos das divisórias em `config.json` (`AppConfig`).
- Nada do bloco entra em log.

**Abordagens consideradas:** janela separada ou aba (sai de vista; o pedido é ficar sempre aberto) — descartadas. Escolhida: `QSplitter` vertical no painel.

**Decisões do builder:** salvar com atraso curto (~1 s) após digitar e ao fechar a janela; cor verde fósforo (#33ff66 em #0a0a0a); o cursor bloco usa `cursorWidth` largo do `QPlainTextEdit`.
