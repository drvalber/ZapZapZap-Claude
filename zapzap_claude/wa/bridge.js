/* ZapZap-Claude bridge: leitura do WhatsApp Web. So abre conversas em openChat e so envia
 * em sendText (na conversa ja aberta, chamado apos o clique do usuario em "Enviar"). Injetado em cada pagina de conta como QWebEngineScript.
 * Funcoes ficam em window.__zzc e retornam valores JSON-serializaveis (ou Promise). */
(function () {
  "use strict";
  if (window.__zzc) return;

  // ===================================================================
  // SELETORES / CONSTANTES DO DOM DO WHATSAPP WEB  (unico lugar!)
  // Ajustes contra uma conta real devem ser feitos SO neste bloco.
  // ===================================================================
  var SEL = {
    paneSide: "#pane-side",
    // linhas da lista lateral (variam entre role=listitem e role=row conforme a versao)
    chatRow: '#pane-side [role="listitem"], #pane-side [role="row"]',
    qr: 'canvas[aria-label*="QR" i], [data-ref]',
    rowCell: '[role="gridcell"]',                 // alvo do clique dentro da linha
    title: "span[title]",                          // titulo da conversa dentro da linha
    preview: "span[dir]:not([title])",             // previa da ultima mensagem
    unreadBadge: '[aria-label*="não lida" i], [aria-label*="nao lida" i], [aria-label*="unread" i]',
    groupIcon: '[data-icon="default-group"], [data-icon="group"], [data-icon*="group" i]',
    anyIcon: "[data-icon]",
    // WhatsApp 2026: icones sao <svg><title>nome</title></svg> (sem data-icon)
    svgIconTitle: "svg > title",
    // previa da ultima mensagem; em grupos comeca com "<span>Remetente</span><span>: </span>"
    lastMsg: '[data-testid="last-msg-status"]',
    youLabel: '[data-testid="you-label"]',
    main: "#main",
    headerTitle: "#main header span[title]",       // formato antigo
    // WhatsApp 2026: o nome fica aqui (emojis como <img alt>); o span[title] do cabecalho
    // passou a ser a lista de participantes.
    headerName: '#main header [data-testid="conversation-info-header-chat-title-name"], #main header [data-testid="conversation-info-header-chat-title"]',
    // alvo do clique para abrir a conversa (2026: exige pointer events com coordenadas)
    rowClickTarget: '[data-testid="cell-frame-container"], [data-testid="cell-frame-title"], [role="gridcell"]',
    rowTitle: '[data-testid="cell-frame-title"] span[title]',
    msgContainer: '[data-testid="msg-container"]',
    msgTextNew: '[data-testid="selectable-text"]',
    quoted: '[data-testid="quoted-message"]',
    msgMeta: '[data-testid="msg-meta"]',
    message: "#main [data-id]",                    // data-id: <true|false>_<numero>@c.us_<hash>
    messageText: "span.selectable-text",
    messagePrePlain: "[data-pre-plain-text]",      // "[10:32, 27/11/2026] Maria: "
    // --- envio (so na conversa ja aberta) ---
    composeBox: 'footer div[contenteditable="true"], footer div[role="textbox"]',
    sendButton: 'footer button[aria-label="Enviar"], footer button[aria-label="Send"], footer [data-icon="send"], footer [data-icon="wds-ic-send-filled"]',
    // --- menu de contexto da linha (clique direito) ---
    rowMenuItem: '[role="application"] li, [role="application"] div[role="button"], [role="application"] [role="menuitem"], [role="menu"] [role="menuitem"]',
    menu: '[role="menu"], [role="application"]'
  };
  var MARK_UNREAD_RE = /marcar como n[ãa]o lida|mark as unread/i;
  // se o menu oferece "Marcar como lida", a conversa JA esta nao lida
  var MARK_READ_RE = /^\s*(marcar como lida|mark as read)\s*$/i;
  // icones/rotulos de status que so aparecem nas mensagens ENVIADAS por mim (2026)
  var OUT_STATUS_ICON_RE = /ic-(read|delivered|sent|pending|clock|check)|dblcheck|msg-check|msg-time/i;
  var OUT_STATUS_LABEL_RE = /^\s*(lida|enviada|entregue|pendente|read|sent|delivered|pending)\s*$/i;
  // data-icon (substring) -> tipo de midia (mesmos valores de models.ChatRef.media)
  var MEDIA_ICONS = [
    ["ptt", "audio"], ["audio", "audio"], ["mic", "audio"],
    ["sticker", "figurinha"],
    ["keyboard-voice", "audio"],
    ["image", "imagem"], ["video", "video"], ["document", "documento"], ["description", "documento"]
  ];
  var TIME_RE = /^(\d{1,2}:\d{2}(\s?[AP]M)?|ontem|yesterday|hoje|today|(seg|ter|qua|qui|sex|s[áa]b|dom|mon|tue|wed|thu|fri|sat|sun)[a-z\-áéç]*|\d{1,2}\/\d{1,2}\/\d{2,4})$/i;
  var PHONE_RE = /^(?:true|false)_(\d+)@c\.us_/;   // so @c.us traz o numero de telefone
  var LID_RE = /^(?:true|false)_\d+@lid_/;           // id opaco (@lid): o WhatsApp esconde o numero
  var SCROLL_SETTLE_MS = 150;
  var OPEN_TIMEOUT_MS = 4000;
  var SEND_BUTTON_TIMEOUT_MS = 2000;
  var MENU_TIMEOUT_MS = 1500;
  var NONEMPTY_ERR = "caixa de texto já tem conteúdo";
  var EMPTY_CHAT_GRACE_MS = 1500;   // espera mensagens aparecerem antes de assumir conversa vazia
  var SEND_CONFIRM_MS = 3000;       // espera a bolha da mensagem enviada aparecer
  var UNCONFIRMED_ERR = "envio não confirmado";
  var EDITOR_SETTLE_MS = 300;
  // Trava da lista lateral: percursos (rolagem) nunca se sobrepoem. Uma chamada que chega com
  // outra em andamento ESPERA a anterior terminar (fila, por ordem de chegada) por ate
  // LIST_LOCK_WAIT_MS; passado isso, falha com LIST_BUSY_ERR sem tocar na lista.
  var LIST_LOCK_WAIT_MS = 30000;
  var LIST_BUSY_ERR = "lista de conversas ocupada por outra operação; tente de novo";
  // ===================================================================

  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function txt(el) { return (el && el.textContent || "").trim(); }
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  function iconNames(root) {
    var names = $$(SEL.anyIcon, root).map(function (e) { return e.getAttribute("data-icon") || ""; });
    $$(SEL.svgIconTitle, root).forEach(function (t) { names.push(txt(t)); });
    return names;
  }

  // Grupo no formato atual: a previa tem um separador ":" depois do nome do remetente
  // (e nao e' o rotulo "Voce:" das proprias mensagens).
  function hasSenderPrefix(row) {
    var lm = $(SEL.lastMsg, row);
    if (!lm || $(SEL.youLabel, lm)) return false;
    return $$("span", lm).some(function (s) {
      return !s.children.length && (s.textContent || "").replace(/ /g, " ").trim() === ":";
    });
  }

  function mediaOf(root) {
    var icons = iconNames(root);
    for (var i = 0; i < icons.length; i++) {
      var name = (icons[i] || "").toLowerCase();
      for (var j = 0; j < MEDIA_ICONS.length; j++) {
        if (name.indexOf(MEDIA_ICONS[j][0]) !== -1) return MEDIA_ICONS[j][1];
      }
    }
    return null;
  }

  function rows() {
    var all = $$(SEL.chatRow);
    // descarta linhas que contem outra linha (evita contar listitem + row aninhados)
    return all.filter(function (r) { return !r.querySelector(SEL.chatRow); });
  }

  function rowTitle(row) {
    var t = $(SEL.rowTitle, row) || $(SEL.title, row);
    return t ? (t.getAttribute("title") || txt(t)) : "";
  }

  function readRow(row) {
    var title = rowTitle(row);
    var badge = $(SEL.unreadBadge, row);
    var unread = null, isUnread = false;
    if (badge) {
      isUnread = true;
      var m = ((badge.getAttribute("aria-label") || "") + " " + txt(badge)).match(/\d+/);
      unread = m ? parseInt(m[0], 10) : null;
    }
    var time = "";
    var leaves = $$("div, span", row).filter(function (e) { return !e.children.length; });
    for (var i = 0; i < leaves.length; i++) {
      if (TIME_RE.test(txt(leaves[i]))) { time = txt(leaves[i]); break; }
    }
    var preview = "";
    var prevs = $$(SEL.preview, row).filter(function (e) {
      return !e.closest(SEL.unreadBadge) && txt(e) && txt(e) !== time;
    });
    if (prevs.length) preview = txt(prevs[prevs.length - 1]);
    return {
      isUnread: isUnread,
      item: {
        title: title, preview: preview, time: time, unread: unread,
        isGroup: !!$(SEL.groupIcon, row) || hasSenderPrefix(row),
        media: mediaOf($(SEL.lastMsg, row) || row)
      }
    };
  }

  function fire(target, types) {
    types.forEach(function (type) {
      target.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: window }));
    });
  }
  // Normaliza \r\n e ignora espacos/quebras finais (unica tolerancia ao comparar texto).
  function normText(t) { return String(t).replace(/\r\n?/g, "\n").replace(/\s+$/, ""); }
  function composeText(box) { return normText(box.innerText || box.textContent || ""); }
  // O editor do WhatsApp 2026 (Lexical) le uma quebra de linha como "\n\n" (paragrafo);
  // para comparar, linhas em branco seguidas contam como uma quebra so.
  function sameCompose(a, b) { return normText(a).replace(/\n+/g, "\n") === normText(b).replace(/\n+/g, "\n"); }
  // Insere no editor: primeiro como o WhatsApp atual espera (beforeinput, tratado pelo
  // Lexical); se o editor ignorar, usa execCommand (editores contenteditable simples).
  // O Lexical chama preventDefault no beforeinput que trata (e atualiza o DOM depois, de forma
  // assincrona) -- por isso o criterio e' defaultPrevented, nunca "o texto mudou?", que
  // inseria o texto duas vezes.
  function editorInput(box, inputType, data) {
    var ev = new InputEvent("beforeinput", { inputType: inputType, data: data, bubbles: true, cancelable: true });
    box.dispatchEvent(ev);
    if (ev.defaultPrevented) return;
    if (inputType === "insertText") document.execCommand("insertText", false, data);
    else document.execCommand("insertLineBreak");
  }
  // Texto de uma bolha: textos, <br> como quebra e emojis-imagem pelo alt.
  function richText(el) {
    var out = "";
    (function rec(n) {
      if (n.nodeType === 3) { out += n.data; return; }
      if (n.nodeType !== 1) return;
      if (n.tagName === "BR") { out += "\n"; return; }
      if (n.tagName === "IMG") { out += n.getAttribute("alt") || ""; return; }
      for (var c = n.firstChild; c; c = c.nextSibling) rec(c);
    })(el);
    return out;
  }
  // Comparacao do texto enviado com a bolha: ignora TODO espaco em branco (quebras de linha
  // sao renderizadas de formas diferentes); o restante precisa ser identico.
  function squash(t) { return String(t).replace(/\s+/g, ""); }
  async function waitFor(fn, ms) {
    var end = Date.now() + ms;
    while (Date.now() < end) {
      var v = fn();
      if (v) return v;
      await sleep(50);
    }
    return fn() || null;
  }

  // Executa fn() com a trava da lista (ver LIST_LOCK_WAIT_MS). Nao reentrante: dentro de fn use
  // so as funcoes internas (scanAll/walk), nunca as da api que tambem pegam a trava.
  var listLock = Promise.resolve();
  function withListLock(fn) {
    var prev = listLock, release;
    var mine = new Promise(function (r) { release = r; });
    listLock = prev.then(function () { return mine; });
    var acquired = Promise.race([
      prev.then(function () { return true; }),
      sleep(LIST_LOCK_WAIT_MS).then(function () { return false; })
    ]);
    return acquired.then(function (ok) {
      if (!ok) { release(); throw new Error(LIST_BUSY_ERR); }
      return Promise.resolve().then(fn).then(
        function (v) { release(); return v; },
        function (e) { release(); throw e; });
    });
  }

  var staleIds = [];   // data-ids da conversa anterior que ainda podem estar no DOM

  var lastOpened = "";  // titulo (da lista) da ultima conversa aberta por openChat

  // Compara titulos tolerando a forma como o cabecalho desenha emojis (img alt) e espacos.
  // (na conversa consigo mesmo o cabecalho acrescenta "(voce)" ao nome)
  function titleKey(s) {
    return String(s || "").replace(/\s*\((voc[eê]|you)\)\s*$/i, "")
      .normalize("NFKC").replace(/[\s️‍]+/g, "");
  }
  function sameTitle(a, b) { return !!a && !!b && (a === b || titleKey(a) === titleKey(b)); }

  function rawHeaderTitle() {
    var n = $(SEL.headerName);
    if (n) return richText(n).replace(/\s+/g, " ").trim();
    var h = $(SEL.headerTitle);
    return h ? (h.getAttribute("title") || txt(h)) : "";
  }
  // Devolve o titulo canonico (o da lista) quando o cabecalho corresponde a ultima conversa
  // aberta; assim o Python pode comparar titulos exatamente.
  function headerTitle() {
    var h = rawHeaderTitle();
    return sameTitle(h, lastOpened) ? lastOpened : h;
  }
  function isMessageEl(e) {
    var id = e.getAttribute("data-id") || "";
    if (e.querySelector(SEL.message) || staleIds.indexOf(id) !== -1) return false;
    return /^(true|false)_/.test(id) || !!$(SEL.msgContainer, e);
  }
  function messageEls() { return $$(SEL.message).filter(isMessageEl); }
  function isFromMe(el) {
    var id = el.getAttribute("data-id") || "";
    if (/^true_/.test(id)) return true;
    if (/^false_/.test(id)) return false;
    var meta = $(SEL.msgMeta, el);
    if (!meta) return false;
    if (iconNames(meta).some(function (n) { return OUT_STATUS_ICON_RE.test(n); })) return true;
    return $$("[aria-label]", meta).some(function (a) { return OUT_STATUS_LABEL_RE.test(a.getAttribute("aria-label") || ""); });
  }
  // Texto proprio da mensagem (ignora a mensagem citada numa resposta).
  function messageTextEl(el) {
    var c = $$(SEL.msgTextNew + ", " + SEL.messageText, el).filter(function (e) { return !e.closest(SEL.quoted); });
    c = c.filter(function (e) { return !c.some(function (o) { return o !== e && o.contains(e); }); });
    return c.length ? c[c.length - 1] : null;
  }
  function messageTime(el) {
    var pre = $(SEL.messagePrePlain, el);
    var m = pre && (pre.getAttribute("data-pre-plain-text") || "").match(/\[(\d{1,2}:\d{2})/);
    if (m) return m[1];
    var meta = $(SEL.msgMeta, el);
    var t = meta && txt(meta).match(/\d{1,2}:\d{2}/);
    return t ? t[0] : "";
  }
  // Clique "de verdade" para o WhatsApp atual: pointer + mouse events com coordenadas.
  function realClick(el, button) {
    var r = el.getBoundingClientRect();
    var b = button || 0;
    var o = { bubbles: true, cancelable: true, view: window, button: b, buttons: b === 2 ? 2 : 1,
      clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 };
    var p = Object.assign({ pointerId: 1, isPrimary: true, pointerType: "mouse" }, o);
    el.dispatchEvent(new PointerEvent("pointerdown", p));
    el.dispatchEvent(new MouseEvent("mousedown", o));
    el.dispatchEvent(new PointerEvent("pointerup", p));
    el.dispatchEvent(new MouseEvent("mouseup", o));
    el.dispatchEvent(new MouseEvent(b === 2 ? "contextmenu" : "click", o));
  }
  function closeMenu() {
    var m = $(SEL.menu);
    [m, document.activeElement, document].forEach(function (t) {
      if (t) t.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true, cancelable: true }));
    });
  }
  // Alvo do clique por PRIORIDADE (querySelector com lista devolve a ordem do DOM, e a
  // primeira gridcell costuma ser a foto, que abre o visualizador em vez da conversa).
  function clickTarget(row) {
    var order = ['[data-testid="cell-frame-container"]', '[data-testid="cell-frame-title"]', SEL.rowCell];
    for (var i = 0; i < order.length; i++) { var el = $(order[i], row); if (el) return el; }
    return row;
  }
  function rowByTitle(title) {
    return rows().filter(function (r) { return rowTitle(r) === title; })[0];
  }
  function messageIds() {
    return $$(SEL.message).map(function (e) { return e.getAttribute("data-id"); });
  }

  // Percorre a lista lateral de cima a baixo (rolando; a lista e virtualizada), chamando
  // visit() a cada passo; se visit retornar true, para onde esta. Restaura o scrollTop
  // original ao terminar sem interrupcao.
  var activeWalks = 0;
  async function walk(visit) {
    var pane = $(SEL.paneSide);
    if (!pane) return;
    // invariante: a trava garante um percurso por vez; se falhar, recusa em vez de embaralhar
    if (activeWalks) throw new Error("percurso da lista sobreposto");
    activeWalks++;
    try { await walkInner(pane, visit); } finally { activeWalks--; }
  }
  async function walkInner(pane, visit) {
    var original = pane.scrollTop;
    pane.scrollTop = 0;
    await sleep(SCROLL_SETTLE_MS);
    var guard = 0;
    while (guard++ < 1000) {
      if (visit()) return;
      if (pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 1) break;
      var before = pane.scrollTop;
      pane.scrollTop = before + Math.max(1, Math.floor(pane.clientHeight * 0.8));
      await sleep(SCROLL_SETTLE_MS);
      if (pane.scrollTop === before) break;
    }
    visit();
    pane.scrollTop = original;
    await sleep(SCROLL_SETTLE_MS);
  }

  async function countTitle(title) {
    return (await scanAll()).filter(function (r) { return r.item.title === title; }).length;
  }

  // Linhas distintas de toda a lista, deduplicadas entre passos de rolagem pela
  // identidade titulo|hora|previa (distingue contatos homonimos).
  async function scanAll() {
    var seen = {}, out = [];
    await walk(function () {
      rows().forEach(function (row) {
        var r = readRow(row);
        var key = [r.item.title, r.item.time, r.item.preview].join("|");
        if (!seen[key]) { seen[key] = true; out.push(r); }
      });
      return false;
    });
    return out;
  }

  async function openChatLocked(title) {
    var count = await countTitle(title);
    if (count === 0) return { ok: false, reason: "not_found" };
    if (count !== 1) return { ok: false, reason: "ambiguous" };
    var prevTitle = rawHeaderTitle();
    var prevIds = messageIds();
    var clicked = false;
    await walk(function () {
      var row = rowByTitle(title);
      if (!row) return false;
      realClick(clickTarget(row), 0);
      clicked = true;
      return true;
    });
    if (!clicked) return { ok: false, reason: "not_opened" };
    var sameChat = sameTitle(prevTitle, title);
    lastOpened = title;
    var started = Date.now();
    var deadline = started + OPEN_TIMEOUT_MS;
    while (Date.now() < deadline) {
      if (sameTitle(rawHeaderTitle(), title)) {
        // o cabecalho pode trocar antes das mensagens: espera as antigas sairem do DOM
        var now = messageIds();
        var stillOld = !sameChat && prevIds.some(function (id) { return now.indexOf(id) !== -1; });
        var waitingFirst = !sameChat && now.length === 0 && Date.now() - started < EMPTY_CHAT_GRACE_MS;
        if (!stillOld && !waitingFirst) { staleIds = []; return { ok: true }; }
      }
      await sleep(50);
    }
    // nao confirmou: leituras futuras ignoram as mensagens da conversa anterior
    if (!sameChat) staleIds = prevIds;
    return { ok: false, reason: "not_opened" };
  }

  async function markUnreadLocked(title) {
    if ((await countTitle(title)) !== 1) return false;
    var found = false;
    await walk(function () {
      var row = rowByTitle(title);
      if (!row) return false;
      var target = clickTarget(row);
      if (target.getBoundingClientRect().width) realClick(target, 2);
      else target.dispatchEvent(new MouseEvent("contextmenu", {
        bubbles: true, cancelable: true, view: window, button: 2, buttons: 2
      }));
      found = true;
      return true;
    });
    if (!found) return false;
    function label(e) { return (e.getAttribute("aria-label") || txt(e)).trim(); }
    var item = await waitFor(function () {
      var items = $$(SEL.rowMenuItem).filter(function (e) {
        return MARK_UNREAD_RE.test(label(e)) || MARK_READ_RE.test(label(e));
      });
      // o mais interno que casa (li > div[role=button])
      return items.filter(function (e) {
        return !items.some(function (o) { return o !== e && e.contains(o); });
      })[0] || null;
    }, MENU_TIMEOUT_MS);
    if (!item) { closeMenu(); return false; }
    // o menu oferece "Marcar como lida": ja esta nao lida; fecha o menu sem mexer
    if (MARK_READ_RE.test(label(item)) && !MARK_UNREAD_RE.test(label(item))) { closeMenu(); return true; }
    if (item.getBoundingClientRect().width) realClick(item, 0);
    else fire(item, ["mousedown", "mouseup", "click"]);
    return true;
  }

  var api = {
    state: function () {
      if ($(SEL.paneSide)) return "ready";
      if ($(SEL.qr)) return "qr";
      return "loading";
    },

    // Rola a lista lateral ate o fim coletando as nao lidas. Nunca clica em linhas.
    // Linhas distintas com o mesmo titulo (homonimos) sao mantidas separadas.
    listUnread: function () {
      return withListLock(async function () {
        var out = [];
        (await scanAll()).forEach(function (r) { if (r.isUnread && r.item.title) out.push(r.item); });
        return out;
      });
    },

    // Quantas linhas distintas (em toda a lista rolavel) tem exatamente esse titulo.
    titleCount: function (title) {
      return withListLock(function () { return countTitle(title); });
    },

    // Abre a conversa. Devolve {ok:true} ou {ok:false, reason}: "not_found" (0 linhas) e
    // "ambiguous" (2+ linhas) recusam ANTES de clicar; "not_opened" = clicou (ou tentou) mas
    // nao confirmou a troca de conversa (pode ter marcado como lida).
    openChat: function (title) {
      return withListLock(function () { return openChatLocked(title); });
    },

    // Digita na caixa da conversa ABERTA e clica Enviar. Uma unica mensagem: quebras de
    // linha viram insertLineBreak (equivale a Shift+Enter), nunca Enter. Nunca abre conversas.
    sendText: async function (text) {
      text = normText(text);
      if (!text.trim()) return { ok: false, error: "texto vazio" };
      var box = $(SEL.composeBox);
      if (!box) return { ok: false, error: "caixa de texto não encontrada" };
      if (composeText(box).trim()) return { ok: false, error: NONEMPTY_ERR };
      box.focus();
      var lines = text.split("\n");
      for (var i = 0; i < lines.length; i++) {
        if (i > 0) editorInput(box, "insertLineBreak", null);
        if (lines[i]) editorInput(box, "insertText", lines[i]);
      }
      await sleep(EDITOR_SETTLE_MS);   // o Lexical atualiza o DOM de forma assincrona
      if (sameCompose(composeText(box), text) === false) {
        return { ok: false, error: "texto da caixa difere do pedido; não enviado" };
      }
      var btn = await waitFor(function () {
        var el = $(SEL.sendButton);
        return el ? (el.closest("button") || el) : null;
      }, SEND_BUTTON_TIMEOUT_MS);
      if (!btn) return { ok: false, error: "botão Enviar não encontrado" };
      // reconfere logo antes de clicar (o usuario pode ter mexido na caixa)
      if (!sameCompose(composeText(box), text)) return { ok: false, error: "texto da caixa mudou; não enviado" };
      var before = messageIds();
      btn.click();   // um unico clique; nunca repete
      // confirma: caixa vazia E uma mensagem NOVA, minha, com o mesmo texto, no fim da conversa
      var want = squash(text);
      var confirmed = await waitFor(function () {
        if (composeText(box)) return false;
        var els = messageEls();
        var last = els[els.length - 1];
        if (!last) return false;
        var id = last.getAttribute("data-id") || "";
        if (!isFromMe(last) || before.indexOf(id) !== -1) return false;
        var t = messageTextEl(last);
        return !!t && squash(richText(t)) === want;
      }, SEND_CONFIRM_MS);
      return confirmed ? { ok: true } : { ok: false, error: UNCONFIRMED_ERR };
    },

    // Marca a conversa como nao lida pelo menu de contexto da linha, sem abri-la.
    // Recusa (false) se o titulo for ausente ou ambiguo.
    markUnread: function (title) {
      return withListLock(function () { return markUnreadLocked(title); });
    },

    // {title, phone}; phone so vem de ids @c.us. Se aparecer um id @lid (o WhatsApp esconde o
    // numero desse contato), acrescenta lid:true; phone continua null nesse caso.
    currentChat: function () {
      var title = headerTitle();
      if (!title) return { title: "", phone: null };
      var phone = null, lid = false;
      var msgs = messageEls();
      for (var i = 0; i < msgs.length && !phone; i++) {
        var id = msgs[i].getAttribute("data-id") || "";
        var m = id.match(PHONE_RE);
        if (m) phone = m[1];
        else if (LID_RE.test(id)) lid = true;
      }
      var out = { title: title, phone: phone };
      if (lid && !phone) out.lid = true;
      return out;
    },

    lastMessages: function (n) {
      if (!(n > 0)) return [];
      return messageEls().slice(-n).map(function (el) {
        var t = messageTextEl(el);
        return {
          fromMe: isFromMe(el),
          text: t ? richText(t).trim() : "",
          time: messageTime(el),
          media: mediaOf(el)
        };
      });
    }
  };

  window.__zzc = api;
})();
