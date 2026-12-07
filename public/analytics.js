/**
 * Privacy-respecting Google Analytics 4 (GA4) client module.
 *
 * Loads gtag.js dynamically only when:
 * 1. /api/config returns a valid GA4 Measurement ID (G-XXXXXXXXXX)
 * 2. The browser has not signaled Do Not Track / Global Privacy Control
 * 3. We are not on localhost (unless ?ga_debug=1 is explicitly set)
 */

const GA_ID_PATTERN = /^G-[A-Z0-9]{4,20}$/i;
const MAX_PARAM_STR_LEN = 100;

let analyticsEnabled = false;
let initPromise = null;

export function isValidMeasurementId(value) {
  return typeof value === "string" && GA_ID_PATTERN.test(value.trim());
}

export function isPrivacyOptedOut() {
  try {
    if (navigator.doNotTrack === "1" || window.doNotTrack === "1") return true;
    if (navigator.globalPrivacyControl === true) return true;
  } catch {
    return false;
  }
  return false;
}

function isLocalHostname() {
  const host = window.location.hostname;
  return host === "localhost" || host === "127.0.0.1" || host === "0.0.0.0";
}

function isDebugRequested() {
  try {
    return new URLSearchParams(window.location.search).get("ga_debug") === "1";
  } catch {
    return false;
  }
}

function sanitizeParams(params) {
  const cleaned = {};
  if (!params || typeof params !== "object") return cleaned;
  for (const [key, rawValue] of Object.entries(params)) {
    if (rawValue === undefined || rawValue === null) continue;
    if (typeof rawValue === "string") {
      cleaned[key] = rawValue.trim().slice(0, MAX_PARAM_STR_LEN);
    } else if (typeof rawValue === "number" && Number.isFinite(rawValue)) {
      cleaned[key] = rawValue;
    } else if (typeof rawValue === "boolean") {
      cleaned[key] = rawValue;
    }
  }
  return cleaned;
}

function ensureGtagStub() {
  window.dataLayer = window.dataLayer || [];
  if (typeof window.gtag !== "function") {
    window.gtag = function gtag() {
      // GA4 gtag.js expects Arguments objects in dataLayer, not plain arrays.
      window.dataLayer.push(arguments);
    };
  }
}

function injectGtagScript(measurementId) {
  const existing = document.querySelector(
    'script[data-ga-loader="true"], script[src*="googletagmanager.com/"]',
  );
  if (existing) return;
  const script = document.createElement("script");
  script.async = true;
  script.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(measurementId)}`;
  script.referrerPolicy = "strict-origin-when-cross-origin";
  script.dataset.gaLoader = "true";
  document.head.appendChild(script);
}

export function initAnalytics() {
  if (initPromise) return initPromise;

  initPromise = (async () => {
    try {
      if (isPrivacyOptedOut()) return false;
      const debugMode = isDebugRequested();
      if (isLocalHostname() && !debugMode) return false;

      const response = await fetch("/api/config", {
        headers: { accept: "application/json" },
        signal: AbortSignal.timeout(3000),
      });
      if (!response.ok) return false;

      const config = await response.json();
      const measurementId =
        typeof config?.ga_measurement_id === "string"
          ? config.ga_measurement_id.trim()
          : "";
      if (!isValidMeasurementId(measurementId)) return false;

      ensureGtagStub();
      analyticsEnabled = true;

      window.gtag("js", new Date());
      window.gtag("config", measurementId, {
        anonymize_ip: true,
        allow_google_signals: false,
        allow_ad_personalization_signals: false,
        transport_type: "beacon",
        ...(debugMode ? { debug_mode: true } : {}),
      });

      injectGtagScript(measurementId);
      return true;
    } catch {
      return false;
    }
  })();

  return initPromise;
}

export function trackEvent(eventName, params = {}) {
  if (!analyticsEnabled || typeof window.gtag !== "function") return;
  try {
    window.gtag("event", eventName, sanitizeParams(params));
  } catch {
    // Analytics must never interrupt user interactions.
  }
}

export function createDebouncedTracker(eventName, delayMs = 600) {
  let timerId = null;
  return (paramsBuilder) => {
    if (timerId !== null) window.clearTimeout(timerId);
    timerId = window.setTimeout(() => {
      timerId = null;
      const params =
        typeof paramsBuilder === "function" ? paramsBuilder() : paramsBuilder;
      if (params) trackEvent(eventName, params);
    }, delayMs);
  };
}
