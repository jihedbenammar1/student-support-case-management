(function () {
  var area = document.querySelector("[data-char-count]");
  var output = document.querySelector("[data-char-output]");
  if (area && output) {
    var maximum = area.getAttribute("data-char-count") || "4000";
    var showCount = function () {
      output.textContent = area.value.length + " / " + maximum;
    };
    area.addEventListener("input", showCount);
    showCount();
  }

  var input = document.querySelector("[data-evidence-input]");
  var list = document.querySelector("[data-evidence-list]");
  var summary = document.querySelector("[data-evidence-summary]");
  var zone = document.querySelector("[data-dropzone]");
  if (!input || !list || typeof DataTransfer === "undefined") {
    return;
  }
  if (zone) {
    zone.classList.add("is-enhanced");
  }
  var selected = [];
  var limit = Number(input.getAttribute("data-max-files") || "5");
  var maxBytes = Number(input.getAttribute("data-max-bytes") || "5242880");
  var syncing = false;
  var allowed = { pdf: true, jpg: true, jpeg: true, png: true };

  function extension(name) {
    var parts = String(name || "").toLowerCase().split(".");
    return parts.length > 1 ? parts.pop() : "";
  }

  function formatSize(bytes) {
    if (bytes < 1024) {
      return bytes + " bytes";
    }
    if (bytes < 1024 * 1024) {
      return (bytes / 1024).toFixed(1) + " KB";
    }
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  }

  function render() {
    list.replaceChildren();
    selected.forEach(function (file, index) {
      var item = document.createElement("li");
      var kind = document.createElement("span");
      kind.className = "file-kind";
      kind.textContent = extension(file.name).toUpperCase() || "FILE";
      var meta = document.createElement("span");
      meta.className = "file-meta";
      var name = document.createElement("span");
      name.className = "file-name";
      name.textContent = file.name;
      var size = document.createElement("span");
      size.className = "hint";
      size.textContent = formatSize(file.size);
      meta.append(name, size);
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "icon-button";
      remove.setAttribute("aria-label", "Remove " + file.name);
      remove.textContent = "\u00d7";
      remove.addEventListener("click", function () {
        selected.splice(index, 1);
        sync("");
      });
      item.append(kind, meta, remove);
      list.append(item);
    });
    list.hidden = selected.length === 0;
  }

  function sync(message) {
    var transfer = new DataTransfer();
    selected.forEach(function (file) {
      transfer.items.add(file);
    });
    syncing = true;
    input.files = transfer.files;
    syncing = false;
    render();
    if (summary) {
      if (message) {
        summary.textContent = message;
      } else if (selected.length) {
        summary.textContent = selected.length + " file" + (selected.length === 1 ? "" : "s") + " selected.";
      } else {
        summary.textContent = "";
      }
    }
  }

  function addFiles(incoming) {
    var rejected = [];
    var skippedForLimit = false;
    incoming.forEach(function (file) {
      var ext = extension(file.name);
      if (!allowed[ext]) {
        rejected.push(file.name + " is not a PDF, JPEG, or PNG.");
        return;
      }
      if (file.size > maxBytes) {
        rejected.push(file.name + " is larger than the allowed size.");
        return;
      }
      if (selected.length >= limit) {
        skippedForLimit = true;
        return;
      }
      selected.push(file);
    });
    var message = rejected.join(" ");
    if (skippedForLimit) {
      message = (message ? message + " " : "") + "At most " + limit + " files can be attached.";
    }
    sync(message);
  }

  input.addEventListener("change", function () {
    if (syncing) {
      return;
    }
    addFiles(Array.prototype.slice.call(input.files));
  });

  if (zone) {
    ["dragenter", "dragover"].forEach(function (name) {
      zone.addEventListener(name, function (event) {
        event.preventDefault();
        zone.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach(function (name) {
      zone.addEventListener(name, function (event) {
        event.preventDefault();
        zone.classList.remove("is-dragover");
      });
    });
    zone.addEventListener("drop", function (event) {
      if (!event.dataTransfer) {
        return;
      }
      addFiles(Array.prototype.slice.call(event.dataTransfer.files));
    });
  }
})();
