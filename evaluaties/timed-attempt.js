/* Timed assessment configuration and exclusive, durable attempt storage. */
(function () {
  "use strict";

  // Redenen voor mislukte bewerkingen (stabiele constanten voor de UI).
  const REASONS = Object.freeze({
    LOCK_UNAVAILABLE: "LOCK_UNAVAILABLE",
    LOCK_INACTIVE: "LOCK_INACTIVE",
    LOCK_API_UNAVAILABLE: "LOCK_API_UNAVAILABLE",
    INVALID_STATE: "INVALID_STATE",
    CORRUPTED_STORAGE: "CORRUPTED_STORAGE",
    STORAGE_QUOTA_EXCEEDED: "STORAGE_QUOTA_EXCEEDED",
    STORAGE_ACCESS_DENIED: "STORAGE_ACCESS_DENIED",
    STORAGE_UNAVAILABLE: "STORAGE_UNAVAILABLE",
    WRITE_VERIFICATION_FAILED: "WRITE_VERIFICATION_FAILED",
    DELETE_VERIFICATION_FAILED: "DELETE_VERIFICATION_FAILED",
    RESET_NOT_ALLOWED: "RESET_NOT_ALLOWED",
  });

  // Nederlandse foutmeldingen per reden (voor errors die open() gooit).
  const MESSAGES = Object.freeze({
    LOCK_UNAVAILABLE: "Deze evaluatie is mogelijk al open in een ander tabblad. Sluit dat tabblad en probeer opnieuw.",
    LOCK_INACTIVE: "De vergrendeling is niet meer actief. Probeer opnieuw.",
    LOCK_API_UNAVAILABLE: "Deze browser ondersteunt de vereiste vergrendeling niet. Vraag hulp aan je leerkracht.",
    INVALID_STATE: "De evaluatie kon niet correct worden gestart. Vraag hulp aan je leerkracht.",
    CORRUPTED_STORAGE: "De opgeslagen poging is beschadigd.",
    STORAGE_QUOTA_EXCEEDED: "Er is onvoldoende browseropslag beschikbaar. Vraag hulp aan je leerkracht.",
    STORAGE_ACCESS_DENIED: "Je browser blokkeert de opslag van deze evaluatie. Vraag hulp aan je leerkracht.",
    STORAGE_UNAVAILABLE: "De opslag is niet beschikbaar. Probeer opnieuw of vraag hulp aan je leerkracht.",
    WRITE_VERIFICATION_FAILED: "De opgeslagen poging kon niet worden gecontroleerd. Probeer opnieuw.",
    DELETE_VERIFICATION_FAILED: "De opgeslagen poging kon niet worden gewist. Vraag hulp aan je leerkracht.",
    RESET_NOT_ALLOWED: "Je kan deze evaluatie niet opnieuw starten zolang ze niet is afgerond.",
  });

  const POLICY_KEYS = ["allowStorageRecovery", "allowActiveReset", "allowCompletedReset"];
  const DEFAULT_POLICY = { allowStorageRecovery: false, allowActiveReset: false, allowCompletedReset: true };
  const PROBE_LENGTH = 16384; // ruimte voor een echte poging

  function validIdentifier(value) {
    return typeof value === "string" && /^[A-Za-z0-9_-]+$/.test(value);
  }

  function validLevel(value) { return ["full", "hint", "minimal"].includes(value); }

  // Afwezig is toegestaan; anders een gewoon object met enkel de drie booleaanse velden.
  function validPolicy(policy) {
    return policy && typeof policy === "object" && !Array.isArray(policy) &&
      Object.keys(policy).every(key => POLICY_KEYS.includes(key) && typeof policy[key] === "boolean");
  }

  function validConfig(config) {
    return config && validIdentifier(config.id) && validIdentifier(config.contentRevision) &&
      (config.kind === "test" || config.kind === "exam") &&
      (!Object.prototype.hasOwnProperty.call(config, "syntaxFeedbackLevel") || validLevel(config.syntaxFeedbackLevel)) &&
      (!Object.prototype.hasOwnProperty.call(config, "resetPolicy") || validPolicy(config.resetPolicy)) &&
      Number.isInteger(config.durationMinutes) && config.durationMinutes > 0 &&
      config.durationMinutes <= (config.kind === "exam" ? 100 : 45);
  }

  // Beleid komt enkel uit het gevalideerde manifest, nooit uit URL-parameters.
  function resolvePolicy(config) {
    const given = config && validPolicy(config.resetPolicy) ? config.resetPolicy : {};
    return Object.freeze(Object.assign({}, DEFAULT_POLICY, given));
  }

  // Zuivere beslissing of een reset mag; status/state komen uit de opgeslagen waarde.
  function resetPermission(policy, status, state, now = Date.now()) {
    const allowed = key => Boolean(policy && policy[key] === true);
    const verdict = ok => (ok ? { ok: true } : { ok: false, reason: REASONS.RESET_NOT_ALLOWED });
    if (status === "corrupted") return verdict(allowed("allowStorageRecovery") && allowed("allowActiveReset"));
    if (state === null || state === undefined) return verdict(false);
    if (state.final) return verdict(allowed("allowCompletedReset"));
    return verdict(allowed("allowActiveReset")); // actief, ook verlopen maar nog niet afgesloten
  }

  async function loadConfig(id) {
    if (!validIdentifier(id)) throw new Error("Ongeldige evaluatie.");
    let manifest;
    try {
      const response = await fetch("evaluaties/assessments.json", { cache: "no-store", credentials: "same-origin" });
      if (!response.ok) throw new Error("manifest unavailable");
      manifest = await response.json();
    } catch (_) {
      throw new Error("De evaluatie-instellingen konden niet worden geladen. Probeer opnieuw.");
    }
    const matches = Array.isArray(manifest?.assessments) ? manifest.assessments.filter(item => item && item.id === id) : [];
    if (matches.length !== 1 || !validConfig(matches[0])) {
      throw new Error("De evaluatie-instellingen zijn ongeldig. Vraag hulp aan je leerkracht.");
    }
    return matches[0];
  }

  function validState(state) {
    const isRecord = value => Boolean(value && typeof value === "object" && !Array.isArray(value));
    if (!isRecord(state) || typeof state.attemptId !== "string" || !state.attemptId.trim() ||
        typeof state.name !== "string" || typeof state.className !== "string" ||
        !Number.isFinite(state.startedAt) || !Number.isFinite(state.deadline) || state.deadline <= state.startedAt) {
      return false;
    }
    if (Object.prototype.hasOwnProperty.call(state, "syntaxFeedbackLevel") && !validLevel(state.syntaxFeedbackLevel)) return false;
    if (state.final === null) return isRecord(state.drafts) && isRecord(state.runs);
    return isRecord(state.final) && Number.isFinite(state.final.finishedAt) &&
      (state.final.reason === "manual" || state.final.reason === "expiry") &&
      Array.isArray(state.final.records) && state.final.records.every(isRecord);
  }

  // Vertaalt een opslagfout naar een reden; de foutnaam blijft bewaard.
  function classify(error) {
    const name = error && typeof error.name === "string" ? error.name : undefined;
    const code = error && error.code;
    let reason = REASONS.STORAGE_UNAVAILABLE;
    if (name === "QuotaExceededError" || name === "NS_ERROR_DOM_QUOTA_REACHED" || code === 22 || code === 1014) {
      reason = REASONS.STORAGE_QUOTA_EXCEEDED;
    } else if (name === "SecurityError") {
      reason = REASONS.STORAGE_ACCESS_DENIED;
    }
    return { reason, errorName: name };
  }

  // Enige logregel: nooit namen, klas, code of ruwe state.
  function failure(operation, reason, errorName) {
    console.warn("[jsik-evaluatie]", operation, reason, errorName);
    return errorName ? { ok: false, reason, errorName } : { ok: false, reason };
  }

  function toError(operation, reason, errorName) {
    const error = new Error(MESSAGES[reason]);
    error.reason = reason;
    if (errorName) error.errorName = errorName;
    console.warn("[jsik-evaluatie]", operation, reason, errorName);
    return error;
  }

  // Leest en classificeert de opgeslagen waarde. Kan getItem-fouten doorgeven.
  function readPersisted(key) {
    const raw = localStorage.getItem(key);
    if (raw === null) return { status: "empty", state: null };
    try {
      const parsed = JSON.parse(raw);
      if (validState(parsed)) return { status: "valid", state: parsed };
    } catch (_) { /* beschadigd */ }
    return { status: "corrupted", state: null };
  }

  async function open(config) {
    if (!validConfig(config)) throw toError("open", REASONS.INVALID_STATE);
    if (!navigator.locks || typeof navigator.locks.request !== "function") {
      throw toError("open", REASONS.LOCK_API_UNAVAILABLE);
    }
    const key = `jsik-attempt:${config.id}:${config.contentRevision}`;
    let unlock;
    const held = new Promise(resolve => { unlock = resolve; });
    let settle;
    const acquired = new Promise(resolve => { settle = resolve; });
    let active = true;
    function release() {
      if (!active) return;
      active = false;
      window.removeEventListener("pagehide", release);
      unlock();
    }
    window.addEventListener("pagehide", release);
    let request;
    try {
      request = navigator.locks.request(`jsik-attempt:${config.id}`, { ifAvailable: true }, async lock => {
        settle(!!lock);
        if (lock) await held;
      });
      // Een afgewezen request na verkrijgen betekent dat de lock verloren is.
      request.catch(() => { settle(false); release(); });
    } catch (_) {
      release();
      throw toError("open", REASONS.LOCK_UNAVAILABLE);
    }
    if (!await acquired || !active) {
      release();
      throw toError("open", REASONS.LOCK_UNAVAILABLE);
    }

    let state = null;
    let status = "ready";
    let lastResult = { ok: true };
    try {
      const persisted = readPersisted(key);
      if (persisted.status === "valid") {
        state = persisted.state;
      } else if (persisted.status === "corrupted") {
        status = "corrupted"; // lock blijft behouden; elke commit wordt geweigerd
        console.warn("[jsik-evaluatie]", "open", REASONS.CORRUPTED_STORAGE);
      } else {
        // Gereedheidstest met een waarde ter grootte van een echte poging.
        const probe = `${key}:probe:${Math.random().toString(36).slice(2)}`;
        const value = "x".repeat(PROBE_LENGTH);
        try {
          localStorage.setItem(probe, value);
          if (localStorage.getItem(probe) !== value) throw new Error("storage unavailable");
        } finally {
          try { localStorage.removeItem(probe); } catch (_) { /* niets meer te doen */ }
        }
      }
    } catch (error) {
      release();
      const c = classify(error);
      throw toError("open", c.reason, c.errorName);
    }

    const copy = value => (value === null ? null : JSON.parse(JSON.stringify(value)));
    const done = result => { lastResult = result; return result; };
    const sync = persisted => {
      state = persisted.state;
      status = persisted.status === "corrupted" ? "corrupted" : "ready";
    };

    function inspect() {
      if (!active) return done(failure("inspect", REASONS.LOCK_INACTIVE));
      try {
        const persisted = readPersisted(key);
        sync(persisted);
        return done({ ok: true, status: persisted.status, state: copy(state) });
      } catch (error) {
        const c = classify(error);
        return done(failure("inspect", c.reason, c.errorName));
      }
    }

    function commitResult(nextState) {
      if (!active) return done(failure("commit", REASONS.LOCK_INACTIVE));
      if (status === "corrupted") return done(failure("commit", REASONS.CORRUPTED_STORAGE));
      if (!validState(nextState)) return done(failure("commit", REASONS.INVALID_STATE));
      try {
        const persisted = readPersisted(key);
        if (persisted.status === "corrupted") {
          sync(persisted);
          return done(failure("commit", REASONS.CORRUPTED_STORAGE));
        }
        // Nooit een andere poging overschrijven.
        if (persisted.status === "valid" && persisted.state.attemptId !== nextState.attemptId) {
          return done(failure("commit", REASONS.INVALID_STATE));
        }
        const serialized = JSON.stringify(nextState);
        const parsed = JSON.parse(serialized);
        if (!validState(parsed)) return done(failure("commit", REASONS.INVALID_STATE));
        localStorage.setItem(key, serialized);
        if (localStorage.getItem(key) !== serialized) return done(failure("commit", REASONS.WRITE_VERIFICATION_FAILED));
        state = parsed;
        return done({ ok: true });
      } catch (error) {
        const c = classify(error);
        return done(failure("commit", c.reason, c.errorName));
      }
    }

    // Verwijdert enkel de sleutel van deze poging, onder de lock en volgens het beleid.
    function resetResult(policy, { expectedAttemptId } = {}) {
      if (!active) return done(failure("reset", REASONS.LOCK_INACTIVE));
      try {
        const persisted = readPersisted(key);
        const permission = resetPermission(policy, persisted.status, persisted.state);
        if (!permission.ok) return done(failure("reset", permission.reason));
        if (expectedAttemptId !== undefined && persisted.status === "valid" &&
            persisted.state.attemptId !== expectedAttemptId) {
          return done(failure("reset", REASONS.RESET_NOT_ALLOWED));
        }
        localStorage.removeItem(key);
        if (localStorage.getItem(key) !== null) return done(failure("reset", REASONS.DELETE_VERIFICATION_FAILED));
        state = null;
        status = "ready";
        return done({ ok: true });
      } catch (error) {
        const c = classify(error);
        return done(failure("reset", c.reason, c.errorName));
      }
    }

    // Compatibiliteit: wissen met standaardbeleid (enkel afgeronde pogingen).
    const clearResult = () => resetResult(DEFAULT_POLICY);

    return {
      get state() { return copy(state); },
      get status() { return status; },
      get lastResult() { return lastResult; },
      isActive() { return active; },
      inspect,
      commitResult,
      commit(nextState) { return commitResult(nextState).ok; },
      resetResult,
      clearResult,
      clear() { return clearResult().ok; },
      release,
    };
  }

  window.addEventListener("pageshow", event => { if (event.persisted) window.location.reload(); });
  window.JSIKTimedAttempt = { loadConfig, open, resolvePolicy, resetPermission, REASONS, MESSAGES };
})();
