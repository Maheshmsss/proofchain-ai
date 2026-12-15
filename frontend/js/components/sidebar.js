export function initSidebar() {
  const sidebar = document.getElementById("sidebar");
  document.getElementById("mobileMenu")?.addEventListener("click", () => sidebar.classList.toggle("open"));
  document.querySelectorAll(".nav-link").forEach(link => {
    link.addEventListener("click", () => sidebar.classList.remove("open"));
  });
}
