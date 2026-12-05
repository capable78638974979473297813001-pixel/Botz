/* Optional voice: Web Speech in, speechSynthesis out. */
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

  function speak(text, onend) {
    var s = synth();
    var cleaned = (text || "").trim();
    if (!s || !cleaned) {
      if (onend) onend();
      return;
    }
    s.cancel();
    held = [];
    root.__botzUtterances = held;
    loadVoices();
    var utter = new SpeechSynthesisUtterance(cleaned);
    utter.rate = 1.02;
    utter.pitch = 0.95;
    if (voices.length) utter.voice = voices[0];
    utter.onend = function () {
      stopWatch();
      if (onend) onend();
    };
    utter.onerror = function () {
      stopWatch();
      if (onend) onend();
    };
    held.push(utter);
    startWatch();
    s.speak(utter);
  }

  function Recognition() {
    return root.SpeechRecognition || root.webkitSpeechRecognition || null;
  }

  function attachTalk(opts) {
    var mic = opts.mic;
    var status = opts.status;
    var field = opts.field;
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
      var rail = document.getElementById("rail");
      if (rail) rail.classList.toggle("listening", on);
    }

    rec.onstart = function () {
      setListening(true);
      if (status) status.textContent = "";
    };
    rec.onresult = function (event) {
      var live = [];
      for (var i = 0; i < event.results.length; i++) {
        live.push(event.results[i][0].transcript);
        if (event.results[i].isFinal) {
          finalText = (finalText + " " + event.results[i][0].transcript).trim();
        }
      }
      if (field) field.value = (finalText || live.join(" ")).trim();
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
      var text = (finalText || (field && field.value) || "").trim();
      finalText = "";
      if (text && onfinal) onfinal(text);
    };

    function start() {
      var s = synth();
      if (s) s.cancel();
      finalText = "";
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

  loadVoices();
  var s = synth();
  if (s) {
    if (s.addEventListener) s.addEventListener("voiceschanged", loadVoices);
    else s.onvoiceschanged = loadVoices;
  }

  root.BotzVoice = {
    speak: speak,
    attachTalk: attachTalk,
    Recognition: Recognition,
  };
})(window);
