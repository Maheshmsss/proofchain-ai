import { initSidebar } from "./components/sidebar.js";
import { setPageTitle } from "./components/header.js";
import { renderOverview } from "./pages/overview.js";
import { renderEvidenceGraph } from "./pages/evidence-graph.js";
import { renderPlaceholder } from "./pages/placeholder.js";
import { renderResourcePage } from "./pages/data-pages.js";
import { renderAIIntelligence } from "./pages/ai-pages.js";
import { api } from "./services/api.js";
import {
  clearSession,
  getAuthState,
  onAuthChange,
  setOrganizations,
  setSession,
} from "./services/auth.js";

const pages = {
  overview: ["Overview", "Your payment and evidence intelligence at a glance."],
  customers: ["Customers", "Manage customer records and their business relationships."],
  invoices: ["Invoices", "Track invoices, due dates, and payment status."],
  payments: ["Payments", "Review incoming payments and invoice allocations."],
  "purchase-orders": ["Purchase Orders", "Manage purchase orders and their supporting evidence."],
  deliveries: ["Deliveries", "Track delivery challans and delivery records."],
  documents: ["Documents & Evidence", "Upload, organize, and inspect supporting business documents."],
  "evidence-graph": ["Evidence Graph", "Explore document connections and review relationship evidence."],
  "ai-intelligence": ["AI Intelligence", "Search evidence with RAG, review summaries, anomalies, and evaluation metrics."],
  investigations: ["Investigations", "Review delayed payments, missing proof, and inconsistencies."],
  reports: ["Reports", "Understand outstanding payments and evidence readiness."],
  "audit-logs": ["Audit Logs", "Review recorded actions across the workspace."],
  settings: ["Settings", "Manage workspace preferences."],
};

export function toast(message, type = "success") {
  const region = document.getElementById("toastRegion");
  const item = document.createElement("div");
  item.className = `toast ${type === "error" ? "error" : ""}`;
  item.textContent = message;
  region.appendChild(item);
  setTimeout(() => item.remove(), 3500);
}

function initialsFor(name) {
  const parts = String(name || "PC").trim().split(/\s+/).filter(Boolean);
  return parts.slice(0, 2).map((part) => part[0].toUpperCase()).join("") || "PC";
}

function syncChrome(state) {
  const gate = document.getElementById("authGate");
  const shell = document.getElementById("appShell");
  if (!gate || !shell) return;

  gate.hidden = state.authenticated;
  shell.hidden = !state.authenticated;
  if (!state.authenticated || !state.user) return;

  const initials = initialsFor(state.user.full_name || state.user.email);
  document.getElementById("userName").textContent = state.user.full_name || state.user.email;
  document.getElementById("userRole").textContent = state.user.role;
  document.getElementById("userInitials").textContent = initials;
  document.getElementById("topUserInitials").textContent = initials;
  document.getElementById("workspaceRole").textContent = `Role: ${state.user.role}`;

  const switcher = document.getElementById("orgSwitcher");
  const orgs = state.organizations.length
    ? state.organizations
    : [{
        organization_id: state.user.organization_id,
        organization_name: `Organization #${state.user.organization_id}`,
        role: state.user.role,
      }];
  switcher.innerHTML = "";
  for (const org of orgs) {
    const option = document.createElement("option");
    option.value = String(org.organization_id);
    option.textContent = `${org.organization_name} (${org.role})`;
    option.selected = Number(org.organization_id) === Number(state.user.organization_id);
    switcher.appendChild(option);
  }
  const activeOrg = orgs.find(
    (org) => Number(org.organization_id) === Number(state.user.organization_id)
  );
  document.getElementById("workspaceAvatar").textContent =
    (activeOrg?.organization_name || "A")[0].toUpperCase();
}

async function loadOrganizations() {
  try {
    const orgs = await api.auth.organizations();
    setOrganizations(orgs);
  } catch {
    setOrganizations([]);
  }
}

async function renderPage() {
  if (!getAuthState().authenticated) return;
  const page = (location.hash || "#overview").slice(1);
  const [title, description] = pages[page] || pages.overview;
  document.querySelectorAll(".nav-link").forEach((link) => {
    link.classList.toggle("active", link.dataset.page === page);
  });
  setPageTitle(title);
  const root = document.getElementById("pageContent");
  if (page === "overview") await renderOverview(root);
  else if (page === "evidence-graph") await renderEvidenceGraph(root);
  else if (page === "ai-intelligence") await renderAIIntelligence(root);
  else if (
    [
      "customers",
      "invoices",
      "payments",
      "purchase-orders",
      "deliveries",
      "documents",
      "investigations",
      "reports",
      "audit-logs",
      "settings",
    ].includes(page)
  ) {
    await renderResourcePage(root, page);
  } else {
    renderPlaceholder(root, title, description);
  }
}

function initAuthUI() {
  const loginForm = document.getElementById("loginForm");
  const registerForm = document.getElementById("registerForm");
  const loginError = document.getElementById("loginError");
  const registerError = document.getElementById("registerError");
  const orgField = document.getElementById("loginOrgField");

  document.querySelectorAll("[data-auth-mode]").forEach((tab) => {
    tab.addEventListener("click", () => {
      const mode = tab.dataset.authMode;
      document.querySelectorAll("[data-auth-mode]").forEach((btn) => {
        btn.classList.toggle("active", btn === tab);
      });
      loginForm.hidden = mode !== "login";
      registerForm.hidden = mode !== "register";
      loginError.textContent = "";
      registerError.textContent = "";
    });
  });

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    loginError.textContent = "";
    const payload = {
      email: loginForm.elements.email.value.trim(),
      password: loginForm.elements.password.value,
    };
    const orgValue = loginForm.elements.organization_id.value.trim();
    if (orgValue) payload.organization_id = Number(orgValue);

    try {
      const tokenResponse = await api.auth.login(payload);
      loginForm.reset();
      orgField.hidden = true;
      setSession(tokenResponse);
      await loadOrganizations();
      await renderPage();
    } catch (error) {
      if (error.status === 409) {
        orgField.hidden = false;
      }
      loginError.textContent = error.message;
    }
  });

  registerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    registerError.textContent = "";
    const payload = {
      organization_name: registerForm.elements.organization_name.value.trim(),
      full_name: registerForm.elements.full_name.value.trim(),
      email: registerForm.elements.email.value.trim(),
      password: registerForm.elements.password.value,
    };
    try {
      const tokenResponse = await api.auth.register(payload);
      registerForm.reset();
      setSession(tokenResponse);
      await loadOrganizations();
      await renderPage();
    } catch (error) {
      registerError.textContent = error.message;
    }
  });

  const handleLogout = async () => {
    try {
      await api.auth.logout(false);
    } catch {
      // Always clear local auth state on sign-out even if token already expired.
    }
    clearSession();
    toast("Signed out");
  };

  document.getElementById("logoutButton")?.addEventListener("click", handleLogout);
  document.getElementById("topLogoutButton")?.addEventListener("click", handleLogout);

  const passwordDialog = document.getElementById("passwordDialog");
  const passwordForm = document.getElementById("passwordForm");
  const passwordError = document.getElementById("passwordError");
  document.getElementById("changePasswordButton")?.addEventListener("click", () => {
    passwordForm.reset();
    passwordError.textContent = "";
    passwordDialog.showModal();
  });
  document.getElementById("passwordCancel")?.addEventListener("click", () => {
    passwordDialog.close();
  });
  passwordForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    passwordError.textContent = "";
    try {
      await api.auth.changePassword({
        current_password: passwordForm.elements.current_password.value,
        new_password: passwordForm.elements.new_password.value,
      });
      passwordDialog.close();
      passwordForm.reset();
      clearSession();
      toast("Password changed. Please sign in again.");
    } catch (error) {
      passwordError.textContent = error.message;
    }
  });

  document.getElementById("orgSwitcher")?.addEventListener("change", async (event) => {
    const targetOrgId = Number(event.target.value);
    if (!targetOrgId) return;
    try {
      const tokenResponse = await api.auth.switchOrganization(targetOrgId);
      setSession(tokenResponse);
      await loadOrganizations();
      await renderPage();
      toast("Switched active organization");
    } catch (error) {
      toast(error.message, "error");
      syncChrome(getAuthState());
    }
  });
}

async function bootstrap() {
  initSidebar();
  initAuthUI();
  onAuthChange((state) => syncChrome(state));

  window.addEventListener("hashchange", renderPage);
  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-page]");
    if (link) {
      event.preventDefault();
      location.hash = `#${link.dataset.page}`;
    }
  });

  try {
    await api.auth.refresh();
    await loadOrganizations();
    await renderPage();
  } catch {
    clearSession();
  }
}

bootstrap();
