/**
 * PerVaq Lab — AutoJob Static Catalog Bridge (apps/ai-job-search/demo-bridge.js)
 * Conecta el dashboard de AutoJob con el catálogo público saneado y particionado
 * (data/manifest.json + data/offers-XX.ndjson + data/clusters.json) cuando
 * se ejecuta de forma estática sin servidor Python local.
 */
(() => {
  window.__AUTOJOB_STATIC_BRIDGE__ = true;
  const originalFetch = window.fetch.bind(window);
  const LS_FAV = "autojob_favorites";
  const LS_SEARCHES = "autojob_demo_saved_searches";
  const LS_FEEDBACK = "autojob_demo_feedback";
  const LS_PROFILE = "autojob_demo_profile";
  const LS_APPLIED = "autojob_demo_applied";
  const LS_DEALBREAKERS = "autojob_demo_dealbreakers";
  const LS_FLASHCARDS = "autojob_demo_flashcards";

  const FLASHCARDS_DECK = [
    { id: "py-gil", topic: "Python", tags: ["python", "backend"], question: "En CPython, ¿cuándo conviene usar multiprocessing frente a threading?", options: ["Para peticiones HTTP concurrentes (I/O-bound)", "Para cálculos CPU-bound que requieren paralelismo real", "Para compartir memoria mutable sin serialización", "Para reducir RAM por worker"], correct_index: 1, explanation: "El GIL serializa bytecode Python en un proceso; en tareas CPU-bound solo multiprocessing usa varios núcleos en paralelo." },
    { id: "ai-rag-chunk", topic: "AI / LLM / RAG", tags: ["ai", "llm", "rag"], question: "En un sistema RAG, ¿por qué se añade solapamiento (overlap) entre chunks de texto?", options: ["Para reducir el total de vectores", "Para evitar cortar contexto clave justo en la frontera entre fragmentos", "Para eliminar embeddings", "Para hacer el LLM determinista"], correct_index: 1, explanation: "Un overlap del 10-20% preserva continuidad semántica cuando una entidad o idea cruza el límite del chunk." },
    { id: "sql-idx", topic: "Backend & SQL", tags: ["sql", "postgres", "backend"], question: "Tienes un índice B-Tree en (company_id, created_at). ¿Qué consulta lo aprovecha peor?", options: ["WHERE company_id = 42 AND created_at > '2026-01-01'", "WHERE company_id = 42 ORDER BY created_at DESC", "WHERE created_at > '2026-01-01' sin company_id", "WHERE company_id = 42"], correct_index: 2, explanation: "Por la regla del prefijo izquierdo, filtrar solo por la segunda columna impide aprovechar bien el índice compuesto." },
    { id: "k8s-probe", topic: "DevOps & Cloud", tags: ["kubernetes", "docker", "devops"], question: "¿Qué diferencia práctica hay entre readinessProbe y livenessProbe en Kubernetes?", options: ["readinessProbe retira tráfico del Pod; livenessProbe reinicia el contenedor", "Ambos reinician el nodo", "livenessProbe solo corre una vez", "readinessProbe borra el Deployment"], correct_index: 0, explanation: "Si el Pod está saturado temporalmente, readiness le quita tráfico sin reiniciarlo; liveness solo reinicia procesos colgados." },
    { id: "ts-narrow", topic: "Frontend / TS", tags: ["typescript", "react", "frontend"], question: "¿Por qué preferir unknown frente a any al tipar un JSON externo en TypeScript?", options: ["unknown ocupa menos en runtime", "unknown obliga a validar/estrechar el tipo antes de usarlo", "any no existe en TS estricto", "unknown convierte JSON en clases"], correct_index: 1, explanation: "any desactiva el tipado; unknown fuerza guardas explícitas evitando fallos en runtime." }
  ];

  const isNativeCapacitor =
    typeof window !== "undefined" &&
    Boolean(window.Capacitor && typeof window.Capacitor.isNativePlatform === "function" && window.Capacitor.isNativePlatform());
  const DATA_BASE = isNativeCapacitor ? "https://pervaq-lab.pages.dev/apps/ai-job-search/data/" : "data/";

  let catalogPromise = null;
  let clustersPromise = null;
  let summaryPromise = null;
  let sdKbPromise = null;
  let lcKbPromise = null;

  const SD_SYNONYMS = {
    cachear: "cache", colas: "queue", cola: "queue", mensajeria: "messaging",
    notificaciones: "notification", acortador: "url", enlaces: "url",
    pagos: "payment", pago: "payment", tarifa: "rate", limite: "limit",
    busqueda: "search", autocompletado: "autocomplete", ubicacion: "location",
    conductores: "driver", viajes: "ride", transmision: "streaming",
    colaborativo: "collaborative", reserva: "reservation", asientos: "seat",
    entradas: "ticket", particionado: "sharding", fragmentacion: "sharding",
    equilibrador: "balancer"
  };

  function sdTokenize(txt) {
    const clean = String(txt || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
    if (!clean) return [];
    return clean.split(/\s+/).filter((p) => p.length >= 2).map((p) => SD_SYNONYMS[p] || p);
  }

  async function loadSdKb() {
    if (!sdKbPromise) {
      sdKbPromise = originalFetch("data/system-design-kb.json", { cache: "no-cache" })
        .then((r) => (r.ok ? r.json() : { entries: [] }))
        .catch(() => ({ entries: [] }));
    }
    return sdKbPromise;
  }

  async function loadLcKb() {
    if (!lcKbPromise) {
      lcKbPromise = originalFetch("data/leetcode-company-kb.json", { cache: "no-cache" })
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null);
    }
    return lcKbPromise;
  }

  function jsonResponse(data, status = 200) {
    return new Response(JSON.stringify(data), {
      status,
      headers: { "Content-Type": "application/json; charset=utf-8" }
    });
  }

  function readLS(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function writeLS(key, val) {
    try {
      localStorage.setItem(key, JSON.stringify(val));
    } catch {
      // Almacenamiento restringido
    }
  }

  async function loadSummary() {
    if (!summaryPromise) {
      summaryPromise = originalFetch(DATA_BASE + "summary.json", { cache: "no-cache" }).then((r) => {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      });
    }
    return summaryPromise;
  }

  async function loadClusters() {
    if (!clustersPromise) {
      clustersPromise = originalFetch(DATA_BASE + "clusters.json", { cache: "no-cache" }).then((r) => {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      });
    }
    return clustersPromise;
  }

  async function loadAllOffers() {
    if (!catalogPromise) {
      catalogPromise = (async () => {
        const manifestRes = await originalFetch(DATA_BASE + "manifest.json", { cache: "no-cache" });
        if (!manifestRes.ok) throw new Error("HTTP " + manifestRes.status);
        const manifest = await manifestRes.json();
        const chunks = Array.isArray(manifest.chunks) ? manifest.chunks : [];

        const texts = await Promise.all(
          chunks.map((c) => originalFetch(DATA_BASE + c.file, { cache: "no-cache" }).then((r) => r.text()))
        );

        const offers = [];
        for (const txt of texts) {
          const lines = txt.split("\n");
          for (let i = 0; i < lines.length; i += 1) {
            const line = lines[i].trim();
            if (!line) continue;
            try {
              offers.push(JSON.parse(line));
            } catch {
              // Ignorar línea malformada
            }
          }
        }
        return offers;
      })();
    }
    return catalogPromise;
  }

  function isSpainOffer(o) {
    const c = String((o.geo && o.geo.country) || "").toLowerCase();
    const rc = String((o.geo && o.geo.region_code) || "").toUpperCase();
    const loc = String(o.location || "").toLowerCase();
    return rc === "ES" || c === "españa" || c === "spain" || loc.includes("españa") || loc.includes("spain");
  }

  function matchesOffer(o, params) {
    const q = (params.get("q") || "").trim().toLowerCase();
    const excludeRaw = (params.get("exclude") || "").trim().toLowerCase();
    const excludeTerms = excludeRaw ? excludeRaw.split(/[,\s]+/).filter(Boolean) : [];
    const workplace = (params.get("workplace") || "").trim().toLowerCase();
    const seniority = (params.get("seniority") || "").trim().toLowerCase();
    const skill = (params.get("skill") || "").trim().toLowerCase();
    const portal = (params.get("portal") || "").trim().toLowerCase();
    const atsProvider = (params.get("ats_provider") || "").trim().toLowerCase();
    const hubId = (params.get("hub_id") || "").trim();
    const onlyRemote = ["1", "true", "yes"].includes((params.get("remote") || "").toLowerCase());
    const onlySpain =
      ["1", "true", "yes"].includes((params.get("spain") || "").toLowerCase()) ||
      ["es", "spain", "españa"].includes((params.get("country") || "").toLowerCase());
    const directAts = ["1", "true", "yes"].includes((params.get("direct_ats") || "").toLowerCase());
    const hideRecruiters = ["1", "true", "yes"].includes((params.get("hide_recruiters") || "").toLowerCase());
    const hideGhosts = ["1", "true", "yes"].includes((params.get("hide_ghosts") || "").toLowerCase());
    const newOnly = ["1", "true", "yes"].includes((params.get("new_only") || "").toLowerCase());
    const new24h = ["1", "true", "yes"].includes((params.get("new_24h") || "").toLowerCase());
    const triage = (params.get("triage") || "").trim().toLowerCase();
    const oppType = (params.get("opp_type") || "").trim().toLowerCase();

    if (new24h) {
      const age = o.age_days;
      if (!o.is_new_24h && !(typeof age === "number" && age <= 1)) {
        if (!o.is_new_3d || Number(o.new_days_left || 0) < 3) return false;
      }
    }
    if (newOnly && !o.is_new_3d) return false;
    if (triage && String(o.triage_bucket || "needs_review").toLowerCase() !== triage) return false;
    if (oppType && String(o.opportunity_type || "direct_role").toLowerCase() !== oppType) return false;
    const dbRules = readLS(LS_DEALBREAKERS, { blocked_companies: [] });
    const blocked = Array.isArray(dbRules.blocked_companies) ? dbRules.blocked_companies : [];
    if (blocked.length && o.company) {
      const coLow = String(o.company).toLowerCase();
      if (blocked.some((b) => b && coLow.includes(String(b).toLowerCase()))) return false;
    }
    if (onlyRemote && !o.remote && o.workplace !== "remote") return false;
    if (onlySpain && !isSpainOffer(o)) return false;
    if (directAts && !o.is_direct_ats) return false;
    if (hideRecruiters && o.is_recruiter) return false;
    if (hideGhosts && o.ghost_level === "high") return false;
    if (portal && String(o.portal || "").toLowerCase() !== portal) return false;
    if (atsProvider && String(o.ats_provider || "").toLowerCase() !== atsProvider) return false;
    if (seniority && String(o.seniority || "").toLowerCase() !== seniority) return false;
    if (workplace && String(o.workplace || "").toLowerCase() !== workplace) return false;
    if (hubId && String((o.geo && o.geo.hub_id) || "") !== hubId) return false;
    if (skill) {
      const skills = (o.skills || []).map((s) => String(s).toLowerCase());
      if (!skills.some((s) => s.includes(skill))) return false;
    }
    if (q || excludeTerms.length) {
      const hay = [
        o.title,
        o.company,
        o.location,
        o.hiring_jurisdiction,
        o.description,
        o.ats_label,
        ...(o.skills || [])
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (q) {
        const orTerms = q.includes("|") ? q.split("|").map((t) => t.trim()).filter(Boolean) : [q];
        if (!orTerms.some((term) => hay.includes(term))) return false;
      }
      if (excludeTerms.length && excludeTerms.some((term) => hay.includes(term))) return false;
    }
    return true;
  }

  function buildClustersFromOffers(list) {
    const map = new Map();
    for (let i = 0; i < list.length; i += 1) {
      const o = list[i];
      if (!o.geo || typeof o.geo.lat !== "number" || typeof o.geo.lon !== "number") continue;
      const id = o.geo.hub_id || `${o.geo.city}-${o.geo.country}`;
      let c = map.get(id);
      if (!c) {
        c = {
          id,
          city: o.geo.city || "Remoto",
          country: o.geo.country || "Global",
          region_code: o.geo.region_code || "",
          lat: o.geo.lat,
          lon: o.geo.lon,
          is_virtual_hub: Boolean(o.geo.is_virtual_hub),
          count: 0,
          remote_count: 0
        };
        map.set(id, c);
      }
      c.count += 1;
      if (o.remote || o.workplace === "remote") c.remote_count += 1;
    }
    return Array.from(map.values()).sort((a, b) => b.count - a.count);
  }

  function shouldIntercept(urlStr) {
    // Si el usuario configuró explícitamente un servidor local/Tailscale remoto, no interceptar
    const customBase = (localStorage.getItem("autojob_server_url") || "").trim();
    if (customBase) return false;
    try {
      const u = new URL(urlStr, window.location.href);
      return u.origin === window.location.origin && u.pathname.startsWith("/api/");
    } catch {
      return false;
    }
  }

  window.fetch = async function bridgedFetch(input, init) {
    const urlStr = typeof input === "string" ? input : input && input.url ? input.url : "";
    if (!shouldIntercept(urlStr)) {
      return originalFetch(input, init);
    }

    const u = new URL(urlStr, window.location.href);
    const path = u.pathname;
    const method = ((init && init.method) || "GET").toUpperCase();
    let body = {};
    if (init && typeof init.body === "string" && init.body.trim().startsWith("{")) {
      try {
        body = JSON.parse(init.body);
      } catch {
        body = {};
      }
    }

    if (path === "/api/health") {
      return jsonResponse({ ok: true, mode: "static-catalog" });
    }

    if (path === "/api/profile") {
      if (method === "POST") {
        writeLS(LS_PROFILE, body);
        return jsonResponse({ ok: true, profile: body, gate: { ready: true } });
      }
      const prof = readLS(LS_PROFILE, {
        name: "Modo Explorador",
        target_role: "Software / AI Engineer",
        skills: ["TypeScript", "Python", "React", "AI"],
        remote_only: false
      });
      return jsonResponse({ ok: true, profile: prof, gate: { ready: true } });
    }

    if (path === "/api/cv/master") {
      return jsonResponse({
        ok: true,
        resume: {
          contact: { name: "Modo Explorador" },
          skills: ["TypeScript", "Python", "React", "AI"],
          stories: []
        }
      });
    }

    if (path === "/api/preferences/dealbreakers") {
      if (method === "POST") {
        const rawB = body.blocked_companies;
        const blocked = Array.isArray(rawB)
          ? rawB.map((x) => String(x).trim()).filter(Boolean)
          : String(rawB || "").split(",").map((x) => x.trim()).filter(Boolean);
        const rules = {
          blocked_companies: blocked,
          min_salary_eur: Number(body.min_salary_eur || 0) || 0,
          no_onsite: Boolean(body.no_onsite)
        };
        writeLS(LS_DEALBREAKERS, rules);
        return jsonResponse({ ok: true, dealbreakers: rules });
      }
      return jsonResponse({ ok: true, dealbreakers: readLS(LS_DEALBREAKERS, { blocked_companies: [], min_salary_eur: 0, no_onsite: false }) });
    }

    if (path === "/api/settings") {
      return jsonResponse({ ok: true, settings: { mode: "static-catalog" } });
    }

    if (path === "/api/ai/config" || path === "/api/ai/status") {
      return jsonResponse({ ok: true, configured: false, mode: "static-catalog" });
    }

    if (path === "/api/pipeline/summary") {
      try {
        return jsonResponse(await loadSummary());
      } catch {
        return jsonResponse({ ok: true, total_available: 0, new_offers_3d: 0, by_portal: {} });
      }
    }

    if (path === "/api/favorites") {
      return jsonResponse({ ok: true, favorites: readLS(LS_FAV, []) });
    }

    if (path === "/api/favorites/toggle") {
      const favs = readLS(LS_FAV, []);
      const key = body.key;
      const idx = favs.findIndex((f) => f.key === key || f === key);
      let active = false;
      if (idx >= 0) {
        favs.splice(idx, 1);
      } else if (key) {
        favs.unshift(body.offer || { key, title: body.title || key, company: body.company || "" });
        active = true;
      }
      writeLS(LS_FAV, favs);
      return jsonResponse({ ok: true, favorited: active, favorites: favs });
    }

    if (path === "/api/saved-searches") {
      if (method === "POST") {
        const list = readLS(LS_SEARCHES, []);
        list.unshift({ id: Date.now().toString(36), ...body });
        writeLS(LS_SEARCHES, list);
        return jsonResponse({ ok: true, searches: list });
      }
      return jsonResponse({ ok: true, searches: readLS(LS_SEARCHES, []) });
    }

    if (path === "/api/saved-searches/delete") {
      const list = readLS(LS_SEARCHES, []).filter((s) => s.id !== body.id);
      writeLS(LS_SEARCHES, list);
      return jsonResponse({ ok: true, searches: list });
    }

    if (path === "/api/feedback") {
      const list = readLS(LS_FEEDBACK, []);
      list.push({ ...body, ts: Date.now() });
      writeLS(LS_FEEDBACK, list.slice(-200));
      return jsonResponse({ ok: true });
    }

    if (path === "/api/offers/map") {
      const params = u.searchParams;
      const hasFilters = [
        "q", "exclude", "workplace", "seniority", "skill", "portal",
        "ats_provider", "hub_id", "remote", "spain", "country",
        "direct_ats", "hide_recruiters", "hide_ghosts", "new_only",
        "new_24h", "triage", "opp_type"
      ].some((k) => Boolean(params.get(k)));
      const limitRaw = params.get("limit");
      const limitN = limitRaw !== null && limitRaw !== "" ? Math.min(250, Math.max(0, Number(limitRaw) || 0)) : 40;
      const offsetN = Math.max(0, Number(params.get("offset") || 0) || 0);

      if (!hasFilters && limitN === 0) {
        try {
          const pre = await loadClusters();
          return jsonResponse({ ...pre, offset: 0, has_more: false, offers: [] });
        } catch {
          // Fallback a carga completa si faltara clusters.json
        }
      }

      const all = await loadAllOffers();
      const filtered = hasFilters ? all.filter((o) => matchesOffer(o, params)) : all;
      const clusters = buildClustersFromOffers(filtered);
      const slice = limitN > 0 ? filtered.slice(offsetN, offsetN + limitN) : [];
      return jsonResponse({
        total_offers: filtered.length,
        visible_offers_count: filtered.length,
        offset: offsetN,
        has_more: offsetN + slice.length < filtered.length,
        clusters,
        offers: slice
      });
    }

    if (path === "/api/offers") {
      const params = u.searchParams;
      const all = await loadAllOffers();
      const summary = await loadSummary().catch(() => ({ by_portal: {}, new_offers_3d: 0 }));
      const filtered = all.filter((o) => matchesOffer(o, params));
      const offsetN = Math.max(0, Number(params.get("offset") || 0) || 0);
      const limitRaw = params.get("limit");
      const limitN = limitRaw !== null && limitRaw !== "" ? Math.max(0, Number(limitRaw) || 0) : 200;
      const slice = limitN > 0 ? filtered.slice(offsetN, offsetN + limitN) : filtered.slice(offsetN);
      return jsonResponse({
        empty: false,
        total_available: all.length,
        total_filtered: filtered.length,
        new_count_3d: summary.new_offers_3d || 0,
        by_portal: summary.by_portal || {},
        offers: slice
      });
    }

    if (path === "/api/offers/describe") {
      const keyQ = (u.searchParams.get("key") || "").trim();
      const urlQ = (u.searchParams.get("url") || "").trim();
      const all = await loadAllOffers().catch(() => []);
      const target = all.find((o) => (keyQ && o.key === keyQ) || (urlQ && o.url === urlQ));
      if (!target) {
        const sum = await loadSummary().catch(() => ({ total_available: 0, by_portal: {} }));
        return jsonResponse({ ok: true, total: sum.total_available || 0, by_portal: sum.by_portal || {} });
      }
      const matched = Array.isArray(target.matched_skills) ? target.matched_skills : [];
      const gaps = Array.isArray(target.gap_skills) ? target.gap_skills : [];
      const cov = Number(target.keyword_coverage_pct || target.unified_match_pct || 60);
      const favs = readLS(LS_FAV, []);
      const isFav = favs.some((f) => (f && f.key ? f.key : f) === target.key);
      const sal = target.salary && typeof target.salary === "object"
        ? `${target.salary.min || ""}-${target.salary.max || ""} ${target.salary.currency || "EUR"}`
        : String(target.salary || "");
      return jsonResponse({
        ok: true,
        offer: target,
        keyword_scan: {
          matched_skills: matched,
          gap_skills: gaps,
          coverage_pct: cov,
          match_tier: target.match_tier || (cov >= 70 ? "strong" : "good")
        },
        classification: {
          seniority: target.seniority || "mid",
          workplace: target.workplace || (target.remote ? "remote" : "onsite"),
          triage_bucket: target.triage_bucket || "needs_review"
        },
        details: {
          description_text: String(target.description || target.snippet || "").trim(),
          highlights: [
            target.hiring_jurisdiction || target.location || (target.remote ? "Remoto" : ""),
            target.is_direct_ats ? "Contratación directa en web de la empresa" : "",
            (target.skills && target.skills.length) ? ("Tecnologías: " + target.skills.slice(0, 6).join(", ")) : ""
          ].filter(Boolean),
          fit_breakdown: {
            stack: Math.min(99, Math.max(20, Math.round(cov))),
            seniority: 82,
            logistics: target.remote || isSpainOffer(target) ? 95 : 65,
            growth: Math.max(40, 95 - gaps.length * 8)
          },
          salary: sal,
          location: String(target.hiring_jurisdiction || target.location || ""),
          remote: Boolean(target.remote),
          portal: String(target.portal || ""),
          posted: String(target.first_seen || target.posted_date || target.discovered_at || ""),
          url: String(target.url || ""),
          is_favorite: isFav,
          live_status: { verdict: "unchecked", reason: "" }
        },
        eval_freshness: { stale: false, old_settings: false, posting_updated: false, evaluated_at: "" }
      });
    }

    if (path === "/api/profile-skills") {
      const prof = readLS(LS_PROFILE, { skills: ["TypeScript", "Python", "React", "AI"] });
      return jsonResponse({ skills: Array.isArray(prof.skills) ? prof.skills : [] });
    }

    if (path === "/api/applied" || path === "/api/applications") {
      const list = readLS(LS_APPLIED, []);
      if (method === "POST") {
        const entry = { id: Date.now().toString(36), status: "applied", applied_at: new Date().toISOString().slice(0, 10), ...body };
        list.unshift(entry);
        writeLS(LS_APPLIED, list.slice(0, 200));
        return jsonResponse({ ok: true, application: entry, applications: list });
      }
      return jsonResponse({ ok: true, applications: list });
    }

    if (path === "/api/outreach/pitch" || path === "/api/outreach/freelance-proposal") {
      const off = body.offer || {};
      const title = String(off.title || "este puesto").trim();
      const comp = String(off.company || "vuestro equipo").trim();
      const sk = (Array.isArray(off.skills) && off.skills.length) ? off.skills.slice(0, 3).join(", ") : "Python / IA";
      const txt = path.endsWith("freelance-proposal")
        ? `Hola,\n\nHe revisado "${title}" y encaja directo con mi experiencia en ${sk}. Puedo entregar un primer hito funcional en 48-72h.\n¿Hacemos una llamada breve de 15 min hoy para alinear requisitos?`
        : `Hola equipo de ${comp},\n\nMe interesa la posición de ${title}. Trabajo a diario con ${sk} y puedo aportar impacto desde la primera semana.\n¿Podemos hablar 10 minutos esta semana?`;
      return jsonResponse({ ok: true, pitch: txt, proposal: txt });
    }

    if (path === "/api/offers/decision-maker") {
      const off = body.offer || {};
      const comp = String(off.company || "").trim();
      const title = String(off.title || "").toLowerCase();
      const team = /ai|ml|llm|data/.test(title) ? "ai_ml" : (/front|react|ui/.test(title) ? "frontend" : "engineering");
      const titles = team === "ai_ml" ? ["Head of AI", "CTO", "Engineering Manager"] : ["Engineering Manager", "CTO", "Technical Recruiter"];
      const qLi = encodeURIComponent(`${comp} ${titles[0]}`);
      const qXr = encodeURIComponent(`site:linkedin.com/in "${comp}" ("${titles[0]}" OR "CTO")`);
      const wfSlug = comp.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      return jsonResponse({
        ok: true,
        company: comp,
        team,
        domain: "",
        target_titles: titles,
        extracted_people: [],
        xray_links: {
          linkedin_people: `https://www.linkedin.com/search/results/people/?keywords=${qLi}`,
          google_xray: `https://www.google.com/search?q=${qXr}`,
          wellfound_company: wfSlug ? `https://wellfound.com/company/${wfSlug}` : ""
        },
        mx_verified: false
      });
    }

    if (path === "/api/contacts/permutate") {
      const norm = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
      const f = norm(body.first_name);
      const l = norm(body.last_name);
      const dom = String(body.domain || "").trim().toLowerCase();
      const cands = f && dom ? [
        ...(l ? [{ email: `${f}.${l}@${dom}`, weight_pct: 45, mx_verified: false }] : []),
        { email: `${f}@${dom}`, weight_pct: 36, mx_verified: false },
        ...(l ? [{ email: `${f[0]}${l}@${dom}`, weight_pct: 14, mx_verified: false }] : [])
      ] : [];
      return jsonResponse({ ok: true, domain: dom, mx_verified: false, candidates: cands });
    }

    if (path === "/api/outreach/followups") {
      const off = body.offer || {};
      const comp = String(off.company || "equipo").trim();
      const role = String(off.title || "el puesto").trim();
      const to = String(body.to_email || "").trim();
      const subj = encodeURIComponent(`Re: ${role} en ${comp}`);
      const steps = [
        { day_offset: 3, label: "Día +3 · Aporte de valor", body: `Hola,\n\nRetomo mi candidatura para ${role} en ${comp}. Encantado de compartir un caso práctico de 10 minutos.` },
        { day_offset: 5, label: "Día +5 · Pregunta directa", body: `Hola,\n\n¿Sigue abierto el proceso de ${role} en ${comp}?` },
        { day_offset: 7, label: "Día +7 · Cierre elegante", body: `Hola,\n\nNo os robo más tiempo; si se reabren prioridades para ${role}, seguimos en contacto.` }
      ].map((s) => ({ ...s, mailto_url: `mailto:${to}?subject=${subj}&body=${encodeURIComponent(s.body)}` }));
      return jsonResponse({ ok: true, followups: steps });
    }

    if (path === "/api/interview/start") {
      const role = String(body.role || body.title || "este puesto").trim();
      const comp = String(body.company || "esta empresa").trim();
      const mode = String(body.mode || "technical").toLowerCase();
      const qs = mode === "client_discovery"
        ? [
            { id: "q1", category_label: "Alcance MVP", question: `El cliente pide "${role}" con presupuesto ajustado. ¿Qué 3 preguntas haces para cerrar un MVP en 1 semana?` },
            { id: "q2", category_label: "Defensa de tarifa", question: "El cliente dice que otros cobran la mitad. ¿Cómo defiendes tu tarifa sin bajar el precio?" },
            { id: "q3", category_label: "Cambios de alcance", question: "A mitad del proyecto pide dos extras gratis dentro del presupuesto cerrado. ¿Qué respondes?" },
            { id: "q4", category_label: "Hitos", question: `¿Cómo divides "${role}" en hitos de 48-72h para generar confianza?` }
          ]
        : [
            { id: "q1", category_label: "Core técnico", question: `Para "${role}" en ${comp}, describe un problema técnico complejo que resolviste y cómo mediste la mejora.` },
            { id: "q2", category_label: "Arquitectura", question: `Si tuvieras que diseñar desde cero un componente crítico para "${role}", ¿qué decisiones tomarías?` },
            { id: "q3", category_label: "Comportamiento", question: "Cuéntame una ocasión con un fallo urgente cerca de una entrega. ¿Cómo actuaste?" },
            { id: "q4", category_label: "Impacto", question: "¿Cuál es el proyecto técnico del que estás más orgulloso y qué métrica cambió?" }
          ];
      return jsonResponse({
        ok: true,
        slug: "static-session",
        mode,
        session: { slug: "static-session", mode, questions: qs },
        questions: qs
      });
    }

    if (path === "/api/interview/evaluate") {
      const ans = String(body.answer || "").trim();
      const words = ans ? ans.split(/\s+/).length : 0;
      const hasNum = /\d/.test(ans);
      const score = Math.min(95, Math.max(38, 42 + Math.min(35, words) + (hasNum ? 15 : 0)));
      const tips = [];
      if (words < 25) tips.push("Desarrolla un poco más el contexto y las decisiones tomadas.");
      if (!hasNum) tips.push("Añade una métrica concreta (tiempo, % mejora, usuarios o presupuesto).");
      if (!tips.length) tips.push("Buena estructura y detalle cuantificable.");
      return jsonResponse({ ok: true, evaluation: { total_score: score, tips, ai_feedback: tips[0] } });
    }

    if (path === "/api/interview/negotiation") {
      const off = body.offer || {};
      return jsonResponse({
        ok: true,
        company: off.company || "Empresa",
        target_anchor: "Tramo alto según impacto",
        market_band: "Referencia mercado Tech",
        walk_away: "Mínimo neto compatible",
        counter_script: "Gracias por la oferta. Con mi experiencia directa en el stack y los resultados previos, busco acercarme al tramo superior del rango.",
        elevator_pitch_30s: `Llevo años construyendo soluciones en ${(off.skills || ["Python", "IA"]).slice(0, 2).join(" y ")}, con foco en entrega rápida y métricas medibles.`
      });
    }

    if (path === "/api/market/reality") {
      const all = await loadAllOffers().catch(() => []);
      const params = u.searchParams;
      const remOnly = ["1", "true", "yes"].includes((params.get("remote") || "").toLowerCase());
      const spOnly = ["1", "true", "yes"].includes((params.get("spain") || "").toLowerCase());
      const minSal = Number(params.get("min_salary") || 0) || 0;
      let matched = 0;
      for (let i = 0; i < all.length; i += 1) {
        const o = all[i];
        if (remOnly && !o.remote && o.workplace !== "remote") continue;
        if (spOnly && !isSpainOffer(o)) continue;
        if (minSal > 0) {
          const sMax = (o.salary && typeof o.salary === "object") ? Number(o.salary.max || o.salary.min || 0) : Number(o.salary || 0);
          if (sMax < minSal) continue;
        }
        matched += 1;
      }
      const pct = all.length ? Math.round((1000 * matched) / all.length) / 10 : 0;
      return jsonResponse({ ok: true, total_catalog: all.length, matching_count: matched, market_pct: pct });
    }

    if (path === "/api/flashcards/due") {
      const fcState = readLS(LS_FLASHCARDS, { cards: {}, streak_days: 0 });
      const cardsMap = fcState.cards || {};
      const skRaw = (u.searchParams.get("skills") || "").toLowerCase();
      const focus = skRaw ? skRaw.split(",").map((s) => s.trim()).filter(Boolean) : [];
      const cards = FLASHCARDS_DECK.map((c) => {
        const st = cardsMap[c.id] || {};
        const hit = focus.some((f) => c.tags.some((t) => t.includes(f) || f.includes(t)));
        return { ...c, _hit: hit ? 1 : 0, _weak: st.status === "weak" ? 1 : 0, card_status: st.status || "unseen" };
      }).sort((a, b) => (b._hit - a._hit) || (b._weak - a._weak));
      const stats = { mastered: 0, review: 0, weak: 0, unseen: 0 };
      cards.forEach((c) => { stats[c.card_status] = (stats[c.card_status] || 0) + 1; });
      return jsonResponse({ ok: true, streak_days: fcState.streak_days || 0, stats, cards });
    }

    if (path === "/api/flashcards/answer") {
      const cid = String(body.card_id || "").trim();
      const fcState = readLS(LS_FLASHCARDS, { cards: {}, streak_days: 0, last_study_date: "" });
      const cardsMap = fcState.cards || {};
      const cur = cardsMap[cid] || { reps: 0 };
      const ok = Boolean(body.correct);
      const reps = ok ? (cur.reps || 0) + 1 : 0;
      cardsMap[cid] = { reps, status: ok ? (reps >= 2 ? "mastered" : "review") : "weak", last_correct: ok };
      const today = new Date().toISOString().slice(0, 10);
      if (fcState.last_study_date !== today) {
        fcState.streak_days = (fcState.streak_days || 0) + 1;
        fcState.last_study_date = today;
      }
      fcState.cards = cardsMap;
      writeLS(LS_FLASHCARDS, fcState);
      return jsonResponse({ ok: true, streak_days: fcState.streak_days, card: cardsMap[cid] });
    }

    if (path === "/api/portfolio/export") {
      const prof = readLS(LS_PROFILE, { name: "Software / AI Engineer", target_role: "Software / AI Engineer", skills: ["Python", "TypeScript", "React", "AI"] });
      const escHtml = (s) => String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
      const sk = (Array.isArray(prof.skills) ? prof.skills : []).map((x) => `<span class="pill">${escHtml(x)}</span>`).join("");
      const htmlDoc = `<!doctype html><html lang="es"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><title>${escHtml(prof.name)} — Portfolio</title><style>body{margin:0;font-family:system-ui,sans-serif;background:#0b1020;color:#edf2ff;padding:32px 18px}main{max-width:820px;margin:0 auto;display:flex;flex-direction:column;gap:20px}.card{background:#131b31;border:1px solid rgba(255,255,255,.1);border-radius:16px;padding:22px}.pill{display:inline-block;margin:4px;padding:5px 11px;border-radius:999px;background:rgba(94,234,212,.14);color:#5eead4}</style></head><body><main><header class="card"><h1>${escHtml(prof.name || "Portfolio")}</h1><p>${escHtml(prof.target_role || "Software / AI Engineer")}</p></header><section class="card"><h2>Stack</h2><div>${sk}</div></section></main></body></html>`;
      return jsonResponse({ ok: true, filename: "portfolio.html", html: htmlDoc });
    }

    if (path === "/api/profile/export-autofill") {
      const prof = readLS(LS_PROFILE, {});
      const db = readLS(LS_DEALBREAKERS, {});
      const parts = String(prof.name || "").trim().split(/\s+/).filter(Boolean);
      const firstName = parts[0] || "";
      const firstSurname = parts.length >= 2 ? (parts.length === 2 ? parts[1] : parts[parts.length - 2]) : "";
      const secondSurname = parts.length >= 3 ? parts[parts.length - 1] : "";
      const minSal = Number(db.min_salary_eur || 0);
      const payload = {
        schema: "jobAutofillProfileV1",
        personal: {
          firstName, preferredName: firstName, middleName: "",
          firstSurname, secondSurname, useBothSurnamesInSingleField: true,
          email: String(prof.email || ""), phoneCountryCode: "+34",
          phoneCountryNameEn: "Spain", phoneCountryNameEs: "España",
          phoneNumber: String(prof.phone || "").replace(/^\+34/, "").replace(/\D/g, ""),
          phoneDefaultMode: "auto",
          linkedin: String(prof.linkedin || ""), github: String(prof.github || ""),
          portfolio: String(prof.portfolio || ""), pronouns: "prefer_not_to_say"
        },
        location: {
          countryEn: "Spain", countryEs: "España", countryIso: "ES",
          nationalityEn: "Spanish", nationalityEs: "Española",
          autonomousCommunity: "", state: "", province: "",
          city: String(prof.city || ""), postalCode: "", address: "", addressLine2: ""
        },
        career: {
          currentCompany: "", currentTitle: String(prof.target_role || ""),
          yearsOfExperience: "", highestDegree: "", university: "", fieldOfStudy: "",
          graduationYear: "", expectedDegree: "", expectedUniversity: "",
          expectedFieldOfStudy: "", expectedGraduationYear: "", gpa: "",
          englishLevel: "", spanishLevel: "Native"
        },
        screening: {
          gender: "prefer_not_to_say", authorizedToWork: "yes", requireSponsorship: "no",
          willingToRelocate: "", workMode: db.no_onsite ? "remote" : "", noticePeriod: "",
          salaryExpectation: minSal > 0 ? `${minSal} EUR` : "", referralSource: "Company Website",
          workedBefore: "no", over18: "yes", veteranStatus: "prefer_not_to_say",
          disabilityStatus: "prefer_not_to_say", ethnicity: "prefer_not_to_say",
          drivingLicense: "", nonCompeteAgreement: "no", autoCheckPrivacyConsent: true
        },
        customRules: minSal > 0 ? [{ keywords: "salary|compensation|salario", answer: `${minSal} EUR` }] : []
      };
      return jsonResponse({ ok: true, filename: "autojob-autofill-profile.json", profile: payload });
    }

    if (path === "/api/interview/company-coding") {
      const kb = await loadLcKb();
      const companies = kb && kb.companies ? kb.companies : {};
      const comp = (u.searchParams.get("company") || "").trim();
      const lim = Math.max(1, Math.min(20, Number(u.searchParams.get("limit") || 8) || 8));
      const keys = Object.keys(companies);
      if (!keys.length) {
        return jsonResponse({
          ok: true, available: false, company: comp, matched_company: "", window: "",
          total_companies: 0, count: 0, problems: [],
          hint: "Sincroniza la KB local con: python tools/sync_leetcode_kb.py --limit-companies 120"
        });
      }
      const norm = comp.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
      let entry = companies[norm] || null;
      if (!entry && norm) {
        const hit = keys.find((k) => norm.includes(k) || k.includes(norm));
        if (hit) entry = companies[hit];
      }
      if (!entry) {
        return jsonResponse({
          ok: true, available: true, company: comp, matched_company: "", window: "",
          total_companies: keys.length, count: 0, problems: [],
          sample_companies: keys.slice(0, 12).map((k) => companies[k].name || k)
        });
      }
      const probs = (entry.problems || []).slice(0, lim);
      return jsonResponse({
        ok: true, available: true, company: comp, matched_company: entry.name || norm,
        window: entry.window || "", total_companies: keys.length, count: probs.length, problems: probs
      });
    }

    if (path === "/api/interview/system-design") {
      const kb = await loadSdKb();
      const entries = Array.isArray(kb && kb.entries) ? kb.entries : [];
      const qTxt = (u.searchParams.get("q") || "").trim();
      const comp = (u.searchParams.get("company") || "").trim().toLowerCase();
      const lim = Math.max(1, Math.min(15, Number(u.searchParams.get("limit") || 6) || 6));
      const qToks = sdTokenize(`${qTxt} ${comp}`);
      const scored = [];
      for (let i = 0; i < entries.length; i += 1) {
        const e = entries[i];
        const bag = sdTokenize([e.title, e.domain, ...(e.keywords || []), ...(e.companies || []), ...(e.components || [])].join(" "));
        let sc = 0;
        for (const qt of qToks) {
          if (bag.includes(qt)) sc += 1.5;
        }
        if (comp && Array.isArray(e.companies) && e.companies.some((c) => c.toLowerCase().includes(comp) || comp.includes(c.toLowerCase()))) {
          sc += 3.5;
        }
        if (sc > 0 || !qToks.length) scored.push([sc, e]);
      }
      scored.sort((a, b) => (b[0] - a[0]) || ((b[1].companies || []).length - (a[1].companies || []).length));
      return jsonResponse({ ok: true, total_kb: entries.length, count: Math.min(lim, scored.length), cards: scored.slice(0, lim).map((x) => x[1]) });
    }

    return jsonResponse(
      {
        ok: false,
        static_mode: true,
        error: "Esta acción requiere ejecutar el servidor local de AutoJob (python server.py)."
      },
      501
    );
  };
})();
