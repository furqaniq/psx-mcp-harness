(function () {
  var root = document.documentElement;
  var KEY = "psx-theme";

  function systemDark() {
    return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }

  function stored() {
    try {
      return localStorage.getItem(KEY);
    } catch (e) {
      return null;
    }
  }

  function apply(dark) {
    root.setAttribute("data-theme", dark ? "dark" : "light");
    var btns = document.querySelectorAll(".theme-toggle");
    for (var i = 0; i < btns.length; i++) {
      btns[i].setAttribute("aria-pressed", dark ? "true" : "false");
      btns[i].setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
    }
  }

  var saved = stored();
  apply(saved ? saved === "dark" : systemDark());

  function toggle() {
    var isDark = root.getAttribute("data-theme") === "dark";
    try {
      localStorage.setItem(KEY, isDark ? "light" : "dark");
    } catch (e) {}
    apply(!isDark);
  }

  document.addEventListener("DOMContentLoaded", function () {
    var btns = document.querySelectorAll(".theme-toggle");
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener("click", toggle);
    }
    apply(root.getAttribute("data-theme") === "dark");
  });

  if (window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: dark)");
    var onChange = function (e) {
      if (!stored()) apply(e.matches);
    };
    if (mq.addEventListener) mq.addEventListener("change", onChange);
    else if (mq.addListener) mq.addListener(onChange);
  }
})();
