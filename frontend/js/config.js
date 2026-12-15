// Central frontend configuration. Change API_BASE_URL if your backend runs elsewhere.
// Match the page protocol so an HTTPS staging/production page never issues a
// mixed-content request to a plaintext API. The refresh cookie stays same-site
// because only the port differs (127.0.0.1:5500 -> 127.0.0.1:8000).
const defaultApiHost = window.location.hostname || "127.0.0.1";
const defaultApiProtocol = window.location.protocol === "https:" ? "https:" : "http:";
export const API_BASE_URL =
  window.PROOFCHAIN_API_URL || `${defaultApiProtocol}//${defaultApiHost}:8000`;
export const APP_NAME = "ProofChain AI";
export const DEMO_MODE = false; // API failures are shown; no fake business data is substituted.
