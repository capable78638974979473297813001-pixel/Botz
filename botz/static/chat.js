(function () {
  "use strict";

  var log = document.getElementById("log");
  var form = document.getElementById("talk");
  var field = document.getElementById("said");
  var mic = document.getElementById("mic");
  var status = document.getElementById("status");
  var via = document.getElementById("via");
  var model = document.getElementById("model");
  var tabs = document.getElementById("tabs");
  var convoField = document.getElementById("conversation_id");
  var months = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];

  if (!form || !field || !log) return;

  function currentId() {
    return convoField ? convoField.value : "";
  }

  function setCurrent(id) {
    if (convoField) convoField.value = id || "";
  }

  function whenLabel(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return "";
    return d.getDate() + " " + months[d.getMonth()];
  }

  function addLine(role, text) {
    var el = document.createElement("div");
    el.className = "line " + (role === "user" ? "you" : "botz");
    el.textContent = text;
    log.classList.remove("empty");
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
  }

  function paintLog(messages) {
    log.textContent = "";
    var list = messages || [];
    if (!list.length) {
      log.classList.add("empty");
      return;
    }
    log.classList.remove("empty");
    list.forEach(function (msg) {
      addLine(msg.role, msg.content);
    });
    log.scrollTop = log.scrollHeight;
  }

  function paintSlips(conversations, activeId) {
    if (!tabs) return;
    var start = document.getElementById("start-another");
    var leftover = [];
    Array.prototype.forEach.call(tabs.querySelectorAll(".slip:not(.fresh)"), function (node) {
      leftover.push(node);
    });
    leftover.forEach(function (node) {
      node.remove();
    });
    (conversations || []).forEach(function (item) {
      var a = document.createElement("a");
      a.className = "slip" + (item.id === activeId ? " on" : "");
      a.href = "/?c=" + encodeURIComponent(item.id);
      a.setAttribute("data-id", item.id);
      var title = document.createElement("span");
      title.className = "slip-title";
      title.textContent = item.title || "—";
      var time = document.createElement("time");
      time.dateTime = item.updated_at || "";
      time.textContent = item.when || whenLabel(item.updated_at);
      a.appendChild(title);
      a.appendChild(time);
      a.addEventListener("click", onSlipClick);
      tabs.appendChild(a);
    });
    if (start && start.parentNode !== tabs) tabs.insertBefore(start, tabs.firstChild);
  }

  function markUrl(id) {
    if (!id || !window.history || !window.history.replaceState) return;
    window.history.replaceState({ c: id }, "", "/?c=" + encodeURIComponent(id));
  }

  function pickModel(id) {
    if (!model || !id) return;
    var found = false;
    Array.prototype.forEach.call(model.options, function (opt) {
      if (opt.value === id) found = true;
    });
    if (found) model.value = id;
  }

  function applyThread(body) {
    if (!body || !body.conversation_id) return;
    setCurrent(body.conversation_id);
    paintLog(body.messages || []);
    paintSlips(body.conversations || [], body.conversation_id);
    pickModel(body.model_id);
    markUrl(body.conversation_id);
    if (status) status.textContent = "";
  }

  function resize() {
    field.style.height = "auto";
    field.style.height = Math.min(field.scrollHeight, 128) + "px";
  }

  function failDetail(res, body) {
    var detail = body && body.detail;
    if (Array.isArray(detail)) detail = detail[0] && detail[0].msg;
    if (res.status === 502 || res.status === 503) return "Could not reply.";
    return detail || "Could not reply.";
  }

  async function send(text, how) {
    var cleaned = (text || "").trim();
    if (!cleaned) return;
    addLine("user", cleaned);
    field.value = "";
    resize();
    if (via) via.value = "type";
    if (status) status.textContent = "";
    document.body.classList.add("waiting");
    try {
      var res = await fetch("/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          content: cleaned,
          via: how || "type",
          model_id: model ? model.value : undefined,
          conversation_id: currentId() || undefined,
        }),
      });
      var body = await res.json().catch(function () {
        return {};
      });
      if (!res.ok) {
        if (status) status.textContent = failDetail(res, body);
        return;
      }
      var reply = (body.reply && body.reply.content) || "";
      addLine("assistant", reply);
      setCurrent(body.conversation_id);
      paintSlips(body.conversations || [], body.conversation_id);
      markUrl(body.conversation_id);
      var speak =
        how === "voice" ||
        document.body.getAttribute("data-speak") === "1";
      if (speak && reply && window.BotzVoice) {
        window.BotzVoice.speak(reply);
      }
    } catch (err) {
      if (status) status.textContent = "Could not reply.";
    } finally {
      document.body.classList.remove("waiting");
    }
  }

  async function openThread(id) {
    if (!id || id === currentId()) return;
    if (status) status.textContent = "";
    try {
      var res = await fetch("/api/chat/" + encodeURIComponent(id));
      var body = await res.json().catch(function () {
        return {};
      });
      if (!res.ok) {
        if (status) status.textContent = failDetail(res, body);
        return;
      }
      applyThread(body);
    } catch (err) {
      if (status) status.textContent = "Could not open.";
    }
  }

  async function startAnother(event) {
    if (event) event.preventDefault();
    try {
      var res = await fetch("/api/chat/new", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ model_id: model ? model.value : undefined }),
      });
      var body = await res.json().catch(function () {
        return {};
      });
      if (!res.ok) {
        if (status) status.textContent = failDetail(res, body);
        return;
      }
      applyThread(body);
      field.focus();
    } catch (err) {
      if (status) status.textContent = "Could not open.";
    }
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    send(field.value, "type");
  });

  field.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send(field.value, "type");
    }
  });
  field.addEventListener("input", resize);
  resize();
  log.scrollTop = log.scrollHeight;

  function onSlipClick(event) {
    event.preventDefault();
    openThread(this.getAttribute("data-id"));
  }

  if (tabs) {
    Array.prototype.forEach.call(tabs.querySelectorAll("a.slip"), function (slip) {
      slip.addEventListener("click", onSlipClick);
    });
  }
  var startForm = document.getElementById("start-another");
  if (startForm) startForm.addEventListener("submit", startAnother);

  window.addEventListener("popstate", function () {
    var params = new URLSearchParams(window.location.search);
    var id = params.get("c");
    if (id) openThread(id);
  });

  if (currentId()) markUrl(currentId());

  if (window.BotzVoice) {
    window.BotzVoice.attachTalk({
      mic: mic,
      status: status,
      field: field,
      onfinal: function (text) {
        send(text, "voice");
      },
    });
  }
})();
