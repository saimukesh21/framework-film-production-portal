document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector("[data-sidebar-toggle]");
  const sidebar = document.querySelector(".sidebar");
  if (toggle && sidebar) toggle.addEventListener("click", () => sidebar.classList.toggle("open"));
  document.querySelectorAll("[data-confirm]").forEach(form => {
    form.addEventListener("submit", event => {
      const message = form.getAttribute("data-confirm") || "Continue with this action?";
      if (!window.confirm(message)) event.preventDefault();
    });
  });
  document.querySelectorAll("[data-dismiss]").forEach(button => {
    button.addEventListener("click", () => button.closest(".flash")?.remove());
  });
});
