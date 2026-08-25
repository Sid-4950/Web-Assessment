/* Mounts server-rendered flash toasts: slide/fade in, auto-dismiss, manual
 * close. No animation loops -- one reveal per toast, respects
 * prefers-reduced-motion via the --duration-* tokens (already 0ms there). */
(function () {
  function dismiss(el) {
    el.classList.remove("is-visible");
    window.setTimeout(() => el.remove(), 220);
  }

  function mount(el) {
    requestAnimationFrame(() => el.classList.add("is-visible"));
    const ms = parseInt(el.dataset.autodismiss || "5000", 10);
    const timer = window.setTimeout(() => dismiss(el), ms);
    const closeBtn = el.querySelector(".toast-close");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => {
        window.clearTimeout(timer);
        dismiss(el);
      });
    }
  }

  document.querySelectorAll(".toast-item").forEach(mount);

  // Expose a helper so future dynamic (JS-triggered) toasts can reuse the
  // same markup/behaviour as server-rendered ones.
  window.LMSToast = {
    push(message, category) {
      const stack = document.getElementById("toastStack");
      if (!stack) return;
      const el = document.createElement("div");
      el.className = `toast-item toast-${category || "info"}`;
      el.setAttribute("role", "status");
      el.dataset.autodismiss = "5000";
      el.innerHTML = `<span>${message}</span><button type="button" class="toast-close" aria-label="Dismiss notification">&times;</button>`;
      stack.appendChild(el);
      mount(el);
    },
  };
})();
