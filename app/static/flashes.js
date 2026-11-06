(function () {
  var holdMs = 4000;
  var fallbackMs = 350;

  function prefersReducedMotion() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function removeFlash(item) {
    if (!item.isConnected) {
      return;
    }
    var list = item.parentNode;
    item.remove();
    if (list && list.classList && list.classList.contains("flashes") && list.children.length === 0) {
      list.remove();
    }
  }

  function dismiss(item) {
    if (!item.isConnected || item.getAttribute("data-dismissing") === "true") {
      return;
    }
    if (item.contains(document.activeElement)) {
      return;
    }
    item.setAttribute("data-dismissing", "true");
    item.classList.add("is-dismissing");
    var finished = false;
    function finish(event) {
      if (finished) {
        return;
      }
      if (event && event.target !== item) {
        return;
      }
      if (event && event.propertyName && event.propertyName !== "opacity") {
        return;
      }
      finished = true;
      removeFlash(item);
    }
    item.addEventListener("transitionend", finish);
    window.setTimeout(finish, prefersReducedMotion() ? 0 : fallbackMs);
  }

  function arm(item) {
    if (item.getAttribute("data-dismiss-armed") === "true") {
      return;
    }
    item.setAttribute("data-dismiss-armed", "true");
    var timer = null;

    function queue() {
      if (timer !== null || item.getAttribute("data-dismissing") === "true" || !item.isConnected) {
        return;
      }
      timer = window.setTimeout(function () {
        timer = null;
        dismiss(item);
      }, holdMs);
    }

    function pause() {
      if (timer === null) {
        return;
      }
      window.clearTimeout(timer);
      timer = null;
    }

    item.addEventListener("mouseenter", pause);
    item.addEventListener("mouseleave", queue);
    item.addEventListener("focusin", pause);
    item.addEventListener("focusout", function () {
      window.setTimeout(function () {
        if (!item.contains(document.activeElement)) {
          queue();
        }
      }, 0);
    });
    queue();
  }

  function init() {
    var items = document.querySelectorAll(".flash-success");
    for (var index = 0; index < items.length; index += 1) {
      arm(items[index]);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
