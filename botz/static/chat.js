(function () {
  "use strict";

  var log = document.getElementById("log");
  var form = document.getElementById("talk");
  var field = document.getElementById("said");
  var mic = document.getElementById("mic");
  var status = document.getElementById("status");
  var via = document.getElementById("via");
  var model = document.getElementById("model");

  if (!form || !field || !log) return;

  function addLine(role, text) {
    var el = document.createElement("div");
    el.className = "line " + (role === "user" ? "you" : "botz");
    el.textContent = text;
    log.classList.remove("empty");
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
  }

  function resize() {
    field.style.height = "auto";
    field.style.height = Math.min(field.scrollHeight, 128) + "px";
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
        }),
      });
      var body = await res.json().catch(function () {
        return {};
      });
      if (!res.ok) {
        var detail = body.detail;
        if (Array.isArray(detail)) detail = detail[0] && detail[0].msg;
        if (status) {
          status.textContent =
            res.status === 502 || res.status === 503
              ? "Could not reply."
              : detail || "Could not reply.";
        }
        return;
      }
      var reply = (body.reply && body.reply.content) || "";
      addLine("assistant", reply);
      if (how === "voice" && reply && window.BotzVoice) {
        window.BotzVoice.speak(reply);
      }
    } catch (err) {
      if (status) status.textContent = "Could not reply.";
    } finally {
      document.body.classList.remove("waiting");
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
