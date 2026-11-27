/* ZapZap-Claude bridge: LEITURA do WhatsApp Web (nao envia nada, nao abre conversas
 * exceto em openChat). Injetado em cada pagina de conta como QWebEngineScript.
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
    main: "#main",
    headerTitle: "#main header span[title]",
    message: "#main [data-id]",                    // data-id: <true|false>_<numero>@c.us_<hash>
    messageText: "span.selectable-text",
    messagePrePlain: "[data-pre-plain-text]",      // "[10:32, 27/11/2026] Maria: "
    // --- envio (so na conversa ja aberta) ---
    composeBox: 'footer div[contenteditable="true"], footer div[role="textbox"]',
    sendButton: 'footer button[aria-label="Enviar"], footer button[aria-label="Send"], footer [data-icon="send"], footer [data-icon="wds-ic-send-filled"]',
    // --- menu de contexto da linha (clique direito) ---
    rowMenuItem: '[role="application"] li, [role="application"] div[role="button"], [role="application"] [role="menuitem"]'
  };
  var MARK_UNREAD_RE = /marcar como n[ãa]o lida|mark as unread/i;
  // data-icon (substring) -> tipo de midia (mesmos valores de models.ChatRef.media)
  var MEDIA_ICONS = [
    ["ptt", "audio"], ["audio", "audio"], ["mic", "audio"],
    ["sticker", "figurinha"],
    ["image", "imagem"], ["video", "video"], ["document", "documento"]
  ];
  var TIME_RE = /^(\d{1,2}:\d{2}(\s?[AP]M)?|ontem|yesterday|hoje|today|(seg|ter|qua|qui|sex|s[áa]b|dom|mon|tue|wed|thu|fri|sat|sun)[a-z\-áéç]*|\d{1,2}\/\d{1,2}\/\d{2,4})$/i;
  var PHONE_RE = /^(?:true|false)_(\d+)@c\.us_/;
  var SCROLL_SETTLE_MS = 150;
  var OPEN_TIMEOUT_MS = 4000;
  var SEND_BUTTON_TIMEOUT_MS = 2000;
  var MENU_TIMEOUT_MS = 1500;
  var NONEMPTY_ERR = "caixa de texto já tem conteúdo";
  var EMPTY_CHAT_GRACE_MS = 1500;   // espera mensagens aparecerem antes de assumir conversa vazia
  // ===================================================================

  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function txt(el) { return (el && el.textContent || "").trim(); }
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  function mediaOf(root) {
    var icons = $$(SEL.anyIcon, root);
    for (var i = 0; i < icons.length; i++) {
      var name = (icons[i].getAttribute("data-icon") || "").toLowerCase();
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
    var t = $(SEL.title, row);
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
        isGroup: !!$(SEL.groupIcon, row), media: mediaOf(row)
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
  async function waitFor(fn, ms) {
    var end = Date.now() + ms;
    while (Date.now() < end) {
      var v = fn();
      if (v) return v;
      await sleep(50);
    }
    return fn() || null;
  }

  var staleIds = [];   // data-ids da conversa anterior que ainda podem estar no DOM

  function headerTitle() {
    var h = $(SEL.headerTitle);
    return h ? (h.getAttribute("title") || txt(h)) : "";
  }
  function messageEls() {
    return $$(SEL.message).filter(function (e) {
      var id = e.getAttribute("data-id") || "";
      return /^(true|false)_/.test(id) && !e.querySelector(SEL.message) && staleIds.indexOf(id) === -1;
    });
  }
  function messageIds() {
    return $$(SEL.message).map(function (e) { return e.getAttribute("data-id"); });
  }

  // Percorre a lista lateral de cima a baixo (rolando; a lista e virtualizada), chamando
  // visit() a cada passo; se visit retornar true, para onde esta. Restaura o scrollTop
  // original ao terminar sem interrupcao.
  async function walk(visit) {
    var pane = $(SEL.paneSide);
    if (!pane) return;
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

  var api = {
    state: function () {
      if ($(SEL.paneSide)) return "ready";
      if ($(SEL.qr)) return "qr";
      return "loading";
    },

    // Rola a lista lateral ate o fim coletando as nao lidas. Nunca clica em linhas.
    // Linhas distintas com o mesmo titulo (homonimos) sao mantidas separadas.
    listUnread: async function () {
      var out = [];
      (await scanAll()).forEach(function (r) { if (r.isUnread && r.item.title) out.push(r.item); });
      return out;
    },

    // Quantas linhas distintas (em toda a lista rolavel) tem exatamente esse titulo.
    titleCount: async function (title) {
      return (await scanAll()).filter(function (r) { return r.item.title === title; }).length;
    },

    // Abre a conversa. Recusa (false) se o titulo for ausente ou ambiguo (!= 1 linha).
    openChat: async function (title) {
      if ((await api.titleCount(title)) !== 1) return false;
      var prevTitle = headerTitle();
      var prevIds = messageIds();
      var clicked = false;
      await walk(function () {
        var row = rows().filter(function (r) { return rowTitle(r) === title; })[0];
        if (!row) return false;
        var target = $(SEL.rowCell, row) || row;
        ["mousedown", "mouseup", "click"].forEach(function (type) {
          target.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: window }));
        });
        clicked = true;
        return true;
      });
      if (!clicked) return false;
      var sameChat = prevTitle === title;
      var started = Date.now();
      var deadline = started + OPEN_TIMEOUT_MS;
      while (Date.now() < deadline) {
        if (headerTitle() === title) {
          // o cabecalho pode trocar antes das mensagens: espera as antigas sairem do DOM
          var now = messageIds();
          var stillOld = !sameChat && prevIds.some(function (id) { return now.indexOf(id) !== -1; });
          var waitingFirst = !sameChat && now.length === 0 && Date.now() - started < EMPTY_CHAT_GRACE_MS;
          if (!stillOld && !waitingFirst) { staleIds = []; return true; }
        }
        await sleep(50);
      }
      // nao confirmou: leituras futuras ignoram as mensagens da conversa anterior
      if (!sameChat) staleIds = prevIds;
      return false;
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
        if (i > 0) document.execCommand("insertLineBreak");
        if (lines[i]) document.execCommand("insertText", false, lines[i]);
      }
      if (composeText(box) !== text) {
        return { ok: false, error: "texto da caixa difere do pedido; não enviado" };
      }
      var btn = await waitFor(function () {
        var el = $(SEL.sendButton);
        return el ? (el.closest("button") || el) : null;
      }, SEND_BUTTON_TIMEOUT_MS);
      if (!btn) return { ok: false, error: "botão Enviar não encontrado" };
      // reconfere logo antes de clicar (o usuario pode ter mexido na caixa)
      if (composeText(box) !== text) return { ok: false, error: "texto da caixa mudou; não enviado" };
      btn.click();
      return { ok: true };
    },

    // Marca a conversa como nao lida pelo menu de contexto da linha, sem abri-la.
    // Recusa (false) se o titulo for ausente ou ambiguo.
    markUnread: async function (title) {
      if ((await api.titleCount(title)) !== 1) return false;
      var found = false;
      await walk(function () {
        var row = rows().filter(function (r) { return rowTitle(r) === title; })[0];
        if (!row) return false;
        var target = $(SEL.rowCell, row) || row;
        target.dispatchEvent(new MouseEvent("contextmenu", {
          bubbles: true, cancelable: true, view: window, button: 2, buttons: 2
        }));
        found = true;
        return true;
      });
      if (!found) return false;
      var item = await waitFor(function () {
        var items = $$(SEL.rowMenuItem).filter(function (e) { return MARK_UNREAD_RE.test(txt(e)); });
        // o mais interno que casa (li > div[role=button])
        return items.filter(function (e) {
          return !items.some(function (o) { return o !== e && e.contains(o); });
        })[0] || null;
      }, MENU_TIMEOUT_MS);
      if (!item) {
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
        return false;
      }
      fire(item, ["mousedown", "mouseup", "click"]);
      return true;
    },

    currentChat: function () {
      var title = headerTitle();
      if (!title) return { title: "", phone: null };
      var phone = null;
      var msgs = messageEls();
      for (var i = 0; i < msgs.length && !phone; i++) {
        var m = (msgs[i].getAttribute("data-id") || "").match(PHONE_RE);
        if (m) phone = m[1];
      }
      return { title: title, phone: phone };
    },

    lastMessages: function (n) {
      if (!(n > 0)) return [];
      return messageEls().slice(-n).map(function (el) {
        var pre = $(SEL.messagePrePlain, el);
        var tm = pre ? (pre.getAttribute("data-pre-plain-text").match(/\[(\d{1,2}:\d{2})/) || [])[1] : "";
        var t = $(SEL.messageText, el);
        return {
          fromMe: el.getAttribute("data-id").indexOf("true_") === 0,
          text: t ? txt(t) : "",
          time: tm || "",
          media: mediaOf(el)
        };
      });
    }
  };

  window.__zzc = api;
})();
