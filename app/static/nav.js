(function () {
  var button = document.querySelector("[data-nav-toggle]");
  var sidebar = document.querySelector("[data-sidebar]");
  if (!button || !sidebar) {
    return;
  }
  button.addEventListener("click", function () {
    var open = sidebar.classList.toggle("is-open");
    button.setAttribute("aria-expanded", open ? "true" : "false");
  });
})();
