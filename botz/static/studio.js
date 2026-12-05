(function () {
  "use strict";

  var shell = document.querySelector(".app-shell");
  var stage = document.querySelector(".studio-stage");
  var palette = document.getElementById("palette");
  var jump = document.getElementById("jump");
  var hits = document.getElementById("palette-hits");

  function rows() {
    return Array.prototype.slice.call(document.querySelectorAll("#rail-scroll .row"));
  }

  function setCompact(on) {
    if (!shell) return;
    shell.classList.toggle("compact", on);
    try {
      localStorage.setItem("botz-rail", on ? "compact" : "open");
    } catch (e) {}
  }

  function openPalette() {
    if (!palette || !jump) return;
    palette.hidden = false;
    jump.value = "";
    filterPalette("");
    jump.focus();
  }

  function closePalette() {
    if (!palette) return;
    palette.hidden = true;
  }

  function filterPalette(q) {
    var query = (q || "").trim().toLowerCase();
    var list = hits;
    if (!list) {
      rows().forEach(function (row) {
        var hay = row.getAttribute("data-name") || "";
        row.style.display = !query || hay.indexOf(query) !== -1 ? "" : "none";
      });
      return;
    }
    list.innerHTML = "";
    rows().forEach(function (row) {
      var hay = row.getAttribute("data-name") || "";
      if (query && hay.indexOf(query) === -1) return;
      var item = document.createElement("a");
      item.href = row.getAttribute("href") || "#";
      item.className = "palette-hit";
      item.textContent = (row.querySelector("strong") || row).textContent.trim();
      list.appendChild(item);
    });
  }

  if (jump) {
    jump.addEventListener("input", function () {
      filterPalette(jump.value);
    });
    jump.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        closePalette();
        jump.blur();
      }
      if (event.key === "Enter") {
        var first = hits && hits.querySelector("a");
        if (first) {
          event.preventDefault();
          first.click();
        }
      }
    });
  }

  document.addEventListener("keydown", function (event) {
    var meta = event.metaKey || event.ctrlKey;
    if (meta && event.key.toLowerCase() === "b") {
      event.preventDefault();
      setCompact(!(shell && shell.classList.contains("compact")));
    }
    if (meta && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (palette && !palette.hidden) closePalette();
      else openPalette();
    }
    if (meta && event.key.toLowerCase() === "d") {
      event.preventDefault();
      var mic = document.getElementById("mic");
      if (mic) mic.click();
    }
    if (event.key === "Escape") closePalette();
  });

  var railToggle = document.getElementById("rail-toggle");
  if (railToggle) {
    railToggle.addEventListener("click", function () {
      setCompact(!(shell && shell.classList.contains("compact")));
    });
  }
  var jumpOpen = document.getElementById("jump-open");
  if (jumpOpen) jumpOpen.addEventListener("click", openPalette);

  try {
    if (localStorage.getItem("botz-rail") === "compact") setCompact(true);
  } catch (e) {}

  var pin = document.getElementById("computer-pin");
  if (pin && stage) {
    pin.addEventListener("click", function () {
      stage.classList.remove("takeover");
      stage.classList.toggle("folded");
      pin.setAttribute("aria-pressed", stage.classList.contains("folded") ? "false" : "true");
    });
  }
  var expand = document.getElementById("computer-expand");
  if (expand && stage) {
    expand.addEventListener("click", function () {
      stage.classList.remove("folded");
      stage.classList.toggle("takeover");
    });
  }

  var pref = "system";
  try {
    pref = localStorage.getItem("botz-appearance") || "system";
  } catch (e) {}
  document.querySelectorAll("[data-theme-set]").forEach(function (btn) {
    if (btn.getAttribute("data-theme-set") === pref) btn.classList.add("on");
    btn.addEventListener("click", function () {
      var next = btn.getAttribute("data-theme-set");
      try {
        localStorage.setItem("botz-appearance", next);
      } catch (e) {}
      var dark =
        next === "dark" ||
        (next === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
      document.documentElement.dataset.theme = dark ? "dark" : "light";
      document.querySelectorAll("[data-theme-set]").forEach(function (b) {
        b.classList.remove("on");
      });
      btn.classList.add("on");
    });
  });
})();
