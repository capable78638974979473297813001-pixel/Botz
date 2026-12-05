/* Chrome Web Speech: prefix, voiceschanged, keep utterances, resume hang. */
(function (root) {
  "use strict";

  var held = [];
  var watch = 0;
  var voices = [];

  function synth() {
    return root.speechSynthesis || null;
  }

  function loadVoices() {
    var s = synth();
    if (!s) return;
    voices = s.getVoices() || [];
  }

  function startWatch() {
    stopWatch();
    watch = root.setInterval(function () {
      var s = synth();
      if (!s || !s.speaking) return;
      s.pause();
      s.resume();
    }, 8000);
  }

  function stopWatch() {
    if (watch) root.clearInterval(watch);
    watch = 0;
  }

  function pickVoice(slot) {
    if (!voices.length) return null;
    return voices[Math.abs(slot || 0) % voices.length];
  }

  function speakReplies(replies, onSpeak) {
    var s = synth();
    if (!s || !replies || !replies.length) {
      if (onSpeak) onSpeak(null);
      return;
    }
    s.cancel();
    held = [];
    root.__botzUtterances = held;
    loadVoices();
    var i = 0;
    function next() {
      if (i >= replies.length) {
        stopWatch();
        if (onSpeak) onSpeak(null);
        return;
      }
      var item = replies[i++];
      var text = (item.spoken || item.content || "").trim();
      if (!text) {
        next();
        return;
      }
      var utter = new SpeechSynthesisUtterance(text);
      var v = item.voice || {};
      utter.rate = typeof v.rate === "number" ? v.rate : 1;
      utter.pitch = typeof v.pitch === "number" ? v.pitch : 1;
      var chosen = pickVoice(v.slot);
      if (chosen) utter.voice = chosen;
      utter.onend = next;
      utter.onerror = next;
      held.push(utter);
      if (onSpeak) onSpeak(item.agent_id || null);
      s.speak(utter);
    }
    startWatch();
    root.setTimeout(next, 80);
  }

  function Recognition() {
    return root.SpeechRecognition || root.webkitSpeechRecognition || null;
  }

  function attachTalk(opts) {
    var mic = opts.mic;
    var status = opts.status;
    var prompt = opts.prompt;
    var dock = opts.dock;
    var onfinal = opts.onfinal;
    if (!mic) return { start: function () {}, stop: function () {} };
    var Ctor = Recognition();
    if (!Ctor) {
      mic.addEventListener("click", function () {
        if (status) status.textContent = "Type instead.";
      });
      return { start: function () {}, stop: function () {} };
    }
    var rec = new Ctor();
    rec.lang = "en-US";
    rec.interimResults = true;
    rec.continuous = false;
    rec.maxAlternatives = 1;
    var listening = false;
    var finalText = "";

    function setListening(on) {
      listening = on;
      mic.classList.toggle("on", on);
      mic.setAttribute("aria-pressed", on ? "true" : "false");
      if (dock) dock.classList.toggle("listening", on);
    }

    rec.onstart = function () {
      setListening(true);
      if (status) status.textContent = "Listening…";
    };
    rec.onresult = function (event) {
      var live = [];
      for (var i = 0; i < event.results.length; i++) {
        live.push(event.results[i][0].transcript);
        if (event.results[i].isFinal) {
          finalText = (finalText + " " + event.results[i][0].transcript).trim();
        }
      }
      if (prompt) prompt.value = (finalText || live.join(" ")).trim();
      if (dock) dock.classList.toggle("empty", !(prompt && prompt.value.trim()));
    };
    rec.onerror = function (event) {
      setListening(false);
      var err = event && event.error;
      if (status) {
        if (err === "not-allowed") status.textContent = "Mic blocked.";
        else if (err === "no-speech" || err === "aborted") status.textContent = "";
        else status.textContent = "Type instead.";
      }
    };
    rec.onend = function () {
      setListening(false);
      var text = (finalText || (prompt && prompt.value) || "").trim();
      finalText = "";
      if (text && onfinal) onfinal(text);
      else if (status) status.textContent = "";
    };

    function start() {
      var s = synth();
      if (s) s.cancel();
      finalText = "";
      if (status) status.textContent = "Listening…";
      try {
        rec.start();
      } catch (err) {
        try {
          rec.abort();
        } catch (ignored) {}
        root.setTimeout(function () {
          try {
            rec.start();
          } catch (again) {
            if (status) status.textContent = "Type instead.";
          }
        }, 120);
      }
    }

    function stop() {
      try {
        rec.stop();
      } catch (err) {}
    }

    mic.addEventListener("click", function () {
      if (listening) stop();
      else start();
    });
    return { start: start, stop: stop };
  }

  function markSpeaking(agentId) {
    document.querySelectorAll(".face.speaking").forEach(function (el) {
      el.classList.remove("speaking");
    });
    if (!agentId) return;
    document.querySelectorAll('[data-agent="' + agentId + '"]').forEach(function (el) {
      el.classList.add("speaking");
    });
  }

  function group(opts) {
    var prompt = opts.prompt;
    var dock = opts.dock;
    var status = opts.status;
    var appId = opts.appId;
    var faces = opts.faces || {};
    var addBubble = opts.addBubble;
    var after = opts.after;

    function syncDock() {
      if (!dock || !prompt) return;
      dock.classList.toggle("empty", !prompt.value.trim());
    }
    if (prompt) {
      prompt.addEventListener("input", syncDock);
      syncDock();
    }

    async function talk(transcript) {
      if (addBubble) addBubble("user", transcript);
      if (prompt) prompt.value = "";
      syncDock();
      if (status) status.textContent = "";
      var response = await fetch("/api/apps/" + appId + "/talk", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ transcript: transcript, mode: "group" }),
      });
      var body = await response.json();
      if (!response.ok) {
        if (status) status.textContent = body.detail || "Voice failed.";
        return;
      }
      (body.replies || []).forEach(function (item) {
        if (addBubble) {
          addBubble(
            item.role || "bot",
            (item.spoken || item.content || "").slice(0, 400),
            item.agent_id,
            item.name
          );
        }
      });
      if (status) status.textContent = "";
      if (after) await after(body);
      speakReplies(body.replies || [], markSpeaking);
    }

    attachTalk({
      mic: opts.mic,
      status: status,
      prompt: prompt,
      dock: dock,
      onfinal: function (text) {
        talk(text);
      },
    });

    return { talk: talk, faces: faces };
  }

  function one(opts) {
    var prompt = opts.prompt;
    var dock = opts.dock;
    var status = opts.status;
    var agentId = opts.agentId;
    var voice = opts.voice || {};

    function syncDock() {
      if (!dock || !prompt) return;
      dock.classList.toggle("empty", !prompt.value.trim());
    }
    if (prompt) {
      prompt.addEventListener("input", syncDock);
      syncDock();
    }

    async function talk(transcript) {
      if (prompt) prompt.value = transcript;
      if (status) status.textContent = "Listening…";
      var created = await fetch("/api/tasks", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ agent_id: agentId, prompt: transcript }),
      });
      var task = await created.json();
      if (!created.ok) {
        if (status) status.textContent = task.detail || "Voice failed.";
        return;
      }
      var ran = await fetch("/api/tasks/" + task.id + "/run", { method: "POST" });
      var body = await ran.json();
      if (!ran.ok) {
        if (status) status.textContent = body.detail || "Voice failed.";
        return;
      }
      if (status) status.textContent = "";
      speakReplies(
        [{ spoken: body.result || "", agent_id: agentId, voice: voice }],
        function (id) {
          markSpeaking(id);
          if (!id && opts.reload !== false) root.location.reload();
        }
      );
    }

    attachTalk({
      mic: opts.mic,
      status: status,
      prompt: prompt,
      dock: dock,
      onfinal: talk,
    });
    return { talk: talk };
  }

  loadVoices();
  var s = synth();
  if (s) {
    if (s.addEventListener) s.addEventListener("voiceschanged", loadVoices);
    else s.onvoiceschanged = loadVoices;
  }

  root.BotzVoice = {
    speakReplies: speakReplies,
    attachTalk: attachTalk,
    group: group,
    one: one,
    Recognition: Recognition,
  };
})(window);
