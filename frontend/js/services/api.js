import { API_BASE_URL } from "../config.js";
import { clearSession, getAccessToken, setSession } from "./auth.js";

let refreshPromise = null;

export class ApiError extends Error {
  constructor(message, status, data = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

async function parseBody(response) {
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    return await response.json();
  }
  return await response.text();
}

function buildError(response, data) {
  const detail = typeof data === "object" && data?.detail
    ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail))
    : `Request failed (${response.status})`;
  const message = response.status === 403 ? `Permission denied: ${detail}` : detail;
  return new ApiError(message, response.status, data);
}

async function refreshAccessToken() {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
    const data = await parseBody(response);
    if (!response.ok) {
      clearSession();
      throw buildError(response, data);
    }
    setSession(data);
    return data;
  })();
  try {
    return await refreshPromise;
  } finally {
    refreshPromise = null;
  }
}

async function rawFetch(path, options = {}, { allowRetry = true } = {}) {
  const headers = {
    ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
    ...options.headers,
  };
  const token = getAccessToken();
  if (token && !headers.Authorization) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    // The API is a different origin in development (different port) and may be a
    // different host in production. Always include cookies so the HttpOnly
    // refresh cookie is sent to /auth/refresh on bootstrap and reload.
    credentials: options.credentials || "include",
    headers,
  });

  if (
    response.status === 401 &&
    allowRetry &&
    !["/auth/login", "/auth/register", "/auth/refresh"].includes(path)
  ) {
    try {
      await refreshAccessToken();
      const updatedHeaders = { ...headers };
      const freshToken = getAccessToken();
      if (freshToken) {
        updatedHeaders.Authorization = `Bearer ${freshToken}`;
      }
      return await fetch(`${API_BASE_URL}${path}`, {
        ...options,
        credentials: path.startsWith("/auth/") ? "include" : (options.credentials || "same-origin"),
        headers: updatedHeaders,
      });
    } catch {
      clearSession();
      return response;
    }
  }
  return response;
}

async function request(path, options = {}, meta = {}) {
  const response = await rawFetch(path, options, meta);
  const data = await parseBody(response);
  if (!response.ok) {
    if (response.status === 401 && !["/auth/login", "/auth/register"].includes(path)) {
      clearSession();
    }
    throw buildError(response, data);
  }
  return data;
}

export const api = {
  url: (path) => `${API_BASE_URL}${path}`,
  get: (path) => request(path),
  post: (path, body) => request(path, { method: "POST", body: JSON.stringify(body) }),
  put: (path, body) => request(path, { method: "PUT", body: JSON.stringify(body) }),
  patch: (path, body) => request(path, { method: "PATCH", body: JSON.stringify(body) }),
  delete: (path) => request(path, { method: "DELETE" }),
  upload: (path, formData) => request(path, { method: "POST", body: formData }),
  async fetchBlob(path) {
    const response = await rawFetch(path, { method: "GET" });
    if (!response.ok) {
      const data = await parseBody(response);
      throw buildError(response, data);
    }
    return await response.blob();
  },
  auth: {
    login: (payload) => request("/auth/login", { method: "POST", body: JSON.stringify(payload) }, { allowRetry: false }),
    register: (payload) => request("/auth/register", { method: "POST", body: JSON.stringify(payload) }, { allowRetry: false }),
    refresh: () => refreshAccessToken(),
    logout: (logoutAll = false) => request("/auth/logout", { method: "POST", body: JSON.stringify({ logout_all: logoutAll }) }, { allowRetry: false }),
    organizations: () => request("/auth/organizations"),
    switchOrganization: (organizationId) => request("/auth/switch-organization", { method: "POST", body: JSON.stringify({ organization_id: organizationId }) }),
    changePassword: (payload) => request("/auth/change-password", { method: "POST", body: JSON.stringify(payload) }, { allowRetry: false }),
    me: () => request("/auth/me"),
  },
};
