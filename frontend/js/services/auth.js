// In-memory authentication state. Tokens are never persisted to localStorage or sessionStorage.
let accessToken = null;
let currentUser = null;
let organizations = [];
const listeners = new Set();

function notify() {
  for (const listener of listeners) {
    try {
      listener(getAuthState());
    } catch {
      // Ignore subscriber errors to keep auth state transitions reliable.
    }
  }
}

export function getAuthState() {
  return {
    authenticated: Boolean(accessToken && currentUser),
    user: currentUser,
    organizations,
  };
}

export function getAccessToken() {
  return accessToken;
}

export function getCurrentUser() {
  return currentUser;
}

export function getOrganizations() {
  return organizations;
}

export function setSession(tokenResponse) {
  accessToken = tokenResponse?.access_token || null;
  currentUser = tokenResponse?.user || null;
  notify();
}

export function setOrganizations(list) {
  organizations = Array.isArray(list) ? list : [];
  notify();
}

export function clearSession() {
  accessToken = null;
  currentUser = null;
  organizations = [];
  notify();
}

export function onAuthChange(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function canCreate() {
  const role = (currentUser?.role || "").toLowerCase();
  return role === "owner" || role === "admin" || role === "analyst";
}

export function canMutate() {
  const role = (currentUser?.role || "").toLowerCase();
  return role === "owner" || role === "admin";
}
