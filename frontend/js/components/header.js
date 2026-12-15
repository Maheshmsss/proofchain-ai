export function setPageTitle(title) {
  const current = document.getElementById("breadcrumbCurrent");
  if (current) current.textContent = title;
}
