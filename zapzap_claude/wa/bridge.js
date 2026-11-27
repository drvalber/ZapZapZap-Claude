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
    title: "span[title]",                          // titulo da conversa dentro da linha
    preview: "span[dir]:not([title])",             // previa da ultima mensagem
    unreadBadge: '[aria-label*="não lida" i], [aria-label*="nao lida" i], [aria-label*="unread" i]',
    groupIcon: '[data-icon="default-group"], [data-icon="group"], [data-icon*="group" i]',
    anyIcon: "[data-icon]",
    main: "#main",
    headerTitle: "#main header span[title]",
    message: "#main [data-id]",                    // data-id: <true|false>_<numero>@c.us_<hash>
    messageText: "span.selectable-text",
    messagePrePlain: "[data-pre-plain-text]"       // "[10:32, 27/11/2026] Maria: "
  };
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

  var api = {
    state: function () {
      if ($(SEL.paneSide)) return "ready";
      if ($(SEL.qr)) return "qr";
      return "loading";
    },

    // Rola a lista lateral ate o fim coletando as nao lidas. Nunca clica em linhas.
    listUnread: async function () {
      var pane = $(SEL.paneSide);
      if (!pane) return [];
      var original = pane.scrollTop;
      var found = {}, order = [];
      function collect() {
        rows().forEach(function (row) {
          var r = readRow(row);
          if (r.isUnread && r.item.title && !found[r.item.title]) {
            found[r.item.title] = r.item;
            order.push(r.item.title);
          }
        });
      }
      pane.scrollTop = 0;
      await sleep(SCROLL_SETTLE_MS);
      var guard = 0;
      while (guard++ < 500) {
        collect();
        if (pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 1) break;
        var before = pane.scrollTop;
        pane.scrollTop = before + Math.max(1, Math.floor(pane.clientHeight * 0.8));
        await sleep(SCROLL_SETTLE_MS);
        if (pane.scrollTop === before) break;
      }
      collect();
      pane.scrollTop = original;
      return order.map(function (t) { return found[t]; });
    },

    titleCount: function (title) {
      return rows().filter(function (r) { return rowTitle(r) === title; }).length;
    },

    openChat: async function (title) {
      var row = rows().filter(function (r) { return rowTitle(r) === title; })[0];
      if (!row) return false;
      var target = $('[role="gridcell"]', row) || row;
      ["mousedown", "mouseup", "click"].forEach(function (type) {
        target.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: window }));
      });
      var deadline = Date.now() + OPEN_TIMEOUT_MS;
      while (Date.now() < deadline) {
        var h = $(SEL.headerTitle);
        if (h && (h.getAttribute("title") || txt(h)) === title) return true;
        await sleep(50);
      }
      return false;
    },

    currentChat: function () {
      var h = $(SEL.headerTitle);
      if (!h) return { title: "", phone: null };
      var phone = null;
      var msgs = $$(SEL.message);
      for (var i = 0; i < msgs.length && !phone; i++) {
        var m = (msgs[i].getAttribute("data-id") || "").match(PHONE_RE);
        if (m) phone = m[1];
      }
      return { title: h.getAttribute("title") || txt(h), phone: phone };
    },

    lastMessages: function (n) {
      var els = $$(SEL.message).filter(function (e) {
        return /^(true|false)_/.test(e.getAttribute("data-id") || "") && !e.querySelector(SEL.message);
      });
      return els.slice(-n).map(function (el) {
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
