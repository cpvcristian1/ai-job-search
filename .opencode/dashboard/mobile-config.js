/**
 * mobile-config.js — Helper de conexión móvil para AutoJob
 * Compatible con Node.js y Navegador / Capacitor WebView
 */
(function(root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.MobileConfig = factory();
  }
}(typeof self !== 'undefined' ? self : this, function() {
  function normalizeServerUrl(val) {
    let s = (val || '').trim();
    if (!s) return '';
    s = s.replace(/\/+$/, '');
    if (!/^https?:\/\//i.test(s)) {
      s = 'https://' + s;
    }
    const u = new URL(s);
    const isPrivateLan = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/.test(u.hostname);
    if (u.protocol === 'http:' && !['localhost', '127.0.0.1'].includes(u.hostname) && !isPrivateLan) {
      throw new Error('Solo se permiten conexiones HTTPS para servidores remotos (Tailscale).');
    }
    return u.origin;
  }

  function apiUrl(baseUrl, path) {
    const cleanPath = path.startsWith('/') ? path : '/' + path;
    if (!baseUrl) return cleanPath;
    return baseUrl.replace(/\/+$/, '') + cleanPath;
  }

  function shouldPromptForServer(isNative, baseUrl) {
    return Boolean(isNative && !baseUrl);
  }

  function isCapacitorNative() {
    return typeof window !== 'undefined' && Boolean(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform());
  }

  function extractSharedLinkedInUrl(rawText) {
    const text = String(rawText || '').trim();
    if (!text) return '';
    const match = text.match(/https?:\/\/(?:[a-z0-9-]+\.)*linkedin\.com\/jobs\/view\/(?:[^\s?#]*-)?(\d{6,})/i);
    if (match) {
      return 'https://www.linkedin.com/jobs/view/' + match[1];
    }
    const urn = text.match(/urn:li:jobPosting:(\d{6,})/i);
    if (urn) {
      return 'https://www.linkedin.com/jobs/view/' + urn[1];
    }
    return '';
  }

  function getLocalLlamaBridge() {
    if (typeof window !== 'undefined' && window.Capacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.LlamaCpp) {
      return window.Capacitor.Plugins.LlamaCpp;
    }
    return null;
  }

  return {
    normalizeServerUrl: normalizeServerUrl,
    apiUrl: apiUrl,
    shouldPromptForServer: shouldPromptForServer,
    isCapacitorNative: isCapacitorNative,
    extractSharedLinkedInUrl: extractSharedLinkedInUrl,
    getLocalLlamaBridge: getLocalLlamaBridge,
  };
}));
