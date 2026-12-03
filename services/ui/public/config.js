// Runtime configuration. In development the UI and the API share an origin
// (Vite proxies /api). The container writes this file from API_BASE at start.
window.__CONFIG__ = { apiBase: "/api/v1" };
