/**
 * slides-app.js — Interfaz móvil guiada estilo presentación PowerPoint (7 diapositivas)
 * Personalidad: Easont Liquid Glass | Iconos: EasontIcons SVG | Mapa: AutoJobMap (Leaflet/altse)
 */
(function () {
  const I = window.EasontIcons;

  const SLIDE_META = {
    1: { step: 1, total: 7, title: 'Tu perfil' },
    2: { step: 2, total: 7, title: 'Qué quieres hacer hoy' },
    3: { step: 3, total: 7, title: 'Explorar ofertas' },
    4: { step: 4, total: 7, title: '¿Encaja contigo?' },
    5: { step: 5, total: 7, title: 'Tu currículum listo' },
    6: { step: 6, total: 7, title: 'Enviar candidatura' },
    7: { step: 7, total: 7, title: 'Practicar entrevista' },
    8: { step: 3, total: 5, title: 'Escribir a empresas' },
  };

  const TEMPLATES = [
    { id: 'modern', label: 'Moderno', note: 'Limpio con acento azul' },
    { id: 'standard', label: 'Clásico', note: 'Estilo corporativo' },
    { id: 'compact_jake', label: 'Compacto', note: 'Todo en 1 página' },
    { id: 'harvard', label: 'Académico', note: 'Prioriza formación' },
  ];

  function loadDismissedKeys() {
    try {
      const raw = JSON.parse(localStorage.getItem('autojob_dismissed_offers') || '[]');
      return Array.isArray(raw) ? raw.map(String).filter(Boolean) : [];
    } catch (_) {
      return [];
    }
  }

  const state = {
    booting: true,
    slide: localStorage.getItem('autojob_has_profile') === '1' ? 2 : 1,
    hasProfile: localStorage.getItem('autojob_has_profile') === '1',
    profile: {},
    masterResume: {},
    uploadingCv: false,
    stories: [],
    storiesOpen: false,
    storiesSaving: false,

    // Slide 3 (Mapa / Lista)
    browseMode: 'map', // 'map' | 'list'
    filterSpain: false,
    filterRemote: false,
    filterNewOnly: false,
    filterNew24h: false,
    filterTriage: '',
    filterOppType: '',
    newOffersCount3d: 0,
    hideNoise: false,
    searchQuery: '',
    mapLoading: false,
    mapError: '',
    mapClusters: [],
    mapTotalOffers: 0,
    remoteCount: 0,
    mapStatusText: '',
    listOffers: [],
    listVisibleCount: 25,
    listTotalFiltered: 0,
    listOffset: 0,
    listLoadingMore: false,
    dismissedKeys: new Set(loadDismissedKeys()),
    sheetOpen: false,
    sheetMode: 'zone', // 'zone' | 'favorites'
    sheetTitle: '',
    sheetMeta: null,
    sheetOffers: [],
    sheetOffset: 0,
    sheetTotalVisible: 0,
    sheetLoading: false,
    sheetLoadingMore: false,
    favorites: [],
    favoriteKeys: new Set(),
    savedSearches: [],
    checkingFavLinks: false,

    // Slide 4 (Match)
    selectedOffer: null,
    inspectQueue: [],
    inspectIndex: -1,
    describeLoading: false,
    describeData: null,
    descExpanded: false,
    confirmedSkills: new Set(),

    // Slide 5 (CV)
    tailorLoading: false,
    tailorError: '',
    tailorResult: null,
    templateId: 'modern',
    maskContact: false,

    // Slide 6 (Apply & Decision-Maker)
    pitchText: '',
    pitchTone: 'professional',
    pitchLoading: false,
    dmLoading: false,
    dmData: null,
    permFirst: '',
    permLast: '',
    permDomain: '',
    permLoading: false,
    permResults: [],
    followupsOpen: false,
    followupsLoading: false,
    followupsList: [],

    // Slide 7 (Interview)
    interviewLoading: false,
    interviewSlug: '',
    interviewQuestions: [],
    interviewIdx: 0,
    interviewAnswer: '',
    interviewEval: null,
    interviewEvalLoading: false,
    recordingVoice: false,
    interviewMode: 'technical', // 'technical' | 'client_discovery' | 'flashcards'
    walkModeActive: false,
    walkModeStep: 'idle', // 'idle' | 'speaking_q' | 'listening' | 'evaluating' | 'speaking_fb'
    marketReality: null,
    marketCalcRemote: true,
    marketCalcSpain: false,
    marketCalcMinSal: 0,
    flashcards: [],
    flashIdx: 0,
    flashStreak: 0,
    flashStats: null,
    flashChoice: null,
    flashLoading: false,
    sdQuery: '',
    sdCards: [],
    sdTotal: 0,
    sdLoading: false,
    lcCompany: '',
    lcMatched: '',
    lcWindow: '',
    lcProblems: [],
    lcAvailable: true,
    lcTotalCompanies: 0,
    lcHint: '',
    lcLoading: false,
    negotiationData: null,
    negotiationLoading: false,

    // Slide 8 (Mercado Oculto, YC & CRM)
    hmTab: 'yc', // 'yc' | 'spain' | 'crm'
    hmRole: 'Software / AI Engineer',
    hmCity: 'Madrid',
    hmPreviewLoading: false,
    hmCompanies: [],
    hmCampaign: null,
    ycQuery: '',
    ycBatch: '',
    ycIndustry: '',
    ycEuRemote: true,
    ycHiringOnly: true,
    ycHasEmailOnly: false,
    ycLoading: false,
    ycLoadingMore: false,
    ycSyncing: false,
    ycCompanies: [],
    ycOffset: 0,
    ycTotalFiltered: 0,
    ycStats: null,
    ycFacets: { batches: [], industries: [] },
    ycDiscoveringDomain: '',
    crmCampaigns: [],
    crmSelectedSlug: '',
    crmActiveCampaign: null,
    crmStatusFilter: 'all',
    crmLoading: false,

    // Ajustes Drawer
    drawerOpen: false,
    trackerRows: [],
    pipelineSummary: null,
    marketTrends: null,
    compareResult: null,
    drawerSettings: {},
    aiStatus: null,
    syncStatus: null,
    portalDoctor: null,
    doctorOpen: false,
    healthOk: false,
    healthText: 'Comprobando conexión...',
    serverPromptNeeded: false,
  };

  const journey = (window.AutoJobJourney && window.AutoJobJourney.createEngine)
    ? window.AutoJobJourney.createEngine()
    : null;

  // --- Helpers de red y seguridad ---
  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatSalary(val) {
    if (!val) return '';
    if (typeof val === 'string') {
      const s = val.trim();
      if (!s || (s.startsWith('{') && s.endsWith('}'))) return '';
      return s;
    }
    if (typeof val === 'number' && val > 0) {
      return Math.round(val).toLocaleString('es-ES') + ' €';
    }
    if (typeof val !== 'object') return '';
    const fmt = (n) => {
      const num = Number(n);
      return num > 0 ? Math.round(num).toLocaleString('es-ES') : '';
    };
    const curRaw = String(val.currency || 'EUR').trim().toUpperCase();
    const sym = (curRaw === 'EUR' || curRaw === '€' || !curRaw) ? '€' : curRaw;
    const p25 = fmt(val.p25_eur);
    const p75 = fmt(val.p75_eur);
    const med = fmt(val.median_eur || val.median);
    if (p25 && p75) {
      return p25 + ' - ' + p75 + ' €/año' + (med ? ' (mediana ' + med + ' €)' : '');
    }
    if (med) return '~' + med + ' €/año';
    const smin = fmt(val.min || val.salary_min);
    const smax = fmt(val.max || val.salary_max);
    if (smin && smax) return smin + ' - ' + smax + ' ' + sym;
    if (smin) return 'Desde ' + smin + ' ' + sym;
    if (smax) return 'Hasta ' + smax + ' ' + sym;
    return '';
  }

  function safeUrl(raw) {
    const u = String(raw || '').trim();
    if (!u) return '';
    try {
      const parsed = new URL(u, window.location.href);
      if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
        return parsed.href;
      }
    } catch (_) {}
    return '';
  }

  function getServerUrl() {
    return localStorage.getItem('autojob_server_url') || '';
  }

  function buildUrl(path) {
    const base = getServerUrl();
    if (window.MobileConfig && window.MobileConfig.apiUrl) {
      return window.MobileConfig.apiUrl(base, path);
    }
    return base ? base.replace(/\/+$/, '') + path : path;
  }

  async function fetchWithTimeout(url, opts, timeoutMs) {
    const ms = timeoutMs || 15000;
    const hasAbort = typeof AbortController !== 'undefined';
    const ctrl = hasAbort ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), ms) : null;
    try {
      const fetchOpts = ctrl ? Object.assign({}, opts || {}, { signal: ctrl.signal }) : (opts || {});
      return await fetch(url, fetchOpts);
    } catch (err) {
      const lowMsg = String((err && err.message) || '').toLowerCase();
      if (err && (err.name === 'AbortError' || lowMsg.includes('abort'))) {
        throw new Error('El servidor tardó demasiado en responder. Comprueba que el cable USB o Tailscale sigue conectado.');
      }
      if (err && (err.name === 'TypeError' || lowMsg.includes('failed to fetch') || lowMsg.includes('load failed') || lowMsg.includes('networkerror'))) {
        const target = getServerUrl() || '127.0.0.1:8931';
        throw new Error('No hay conexión con el servidor del PC (' + target + '). Revisa el cable USB o Ajustes.');
      }
      throw err;
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  function defaultTimeoutForPath(path) {
    const p = String(path || '');
    if (
      p.startsWith('/api/cv/tailor') ||
      p.startsWith('/api/upload-cv') ||
      p.startsWith('/api/interview/') ||
      p.startsWith('/api/campaigns/create') ||
      p.startsWith('/api/portals/sync') ||
      p.startsWith('/api/ai/test') ||
      p.startsWith('/api/outreach/pitch') ||
      p.startsWith('/api/ai/generate')
    ) {
      return 90000;
    }
    if (p.startsWith('/api/cv/render') || p.startsWith('/api/linkedin/inspect')) {
      return 30000;
    }
    return 15000;
  }

  async function api(path, opts, timeoutMs) {
    const o = opts || {};
    const isNative = window.MobileConfig && window.MobileConfig.isCapacitorNative && window.MobileConfig.isCapacitorNative();
    const hasBridge = Boolean(typeof window !== 'undefined' && window.__AUTOJOB_STATIC_BRIDGE__);
    if (isNative && !getServerUrl() && !hasBridge) {
      throw new Error('Conecta primero el servidor de tu PC en Ajustes.');
    }
    const token = localStorage.getItem('autojob_api_token') || '';
    const headers = Object.assign({}, o.headers || {});
    if (token && !headers['Authorization']) {
      headers['Authorization'] = 'Bearer ' + token;
    }
    const effectiveTimeout = timeoutMs || defaultTimeoutForPath(path);
    const res = await fetchWithTimeout(buildUrl(path), Object.assign({}, o, { headers }), effectiveTimeout);
    const txt = await res.text();
    let json = null;
    try { json = txt ? JSON.parse(txt) : {}; } catch (_) {}
    if (!res.ok) {
      const msg = (json && (json.error || json.detail)) || txt || ('HTTP ' + res.status);
      if (String(msg).trim().startsWith('<')) {
        throw new Error('No hay respuesta del servidor AutoJob. Revisa Ajustes.');
      }
      throw new Error(msg);
    }
    return json !== null ? json : {};
  }

  let toastTimer = null;
  function showToast(msg) {
    const el = document.getElementById('toastPill');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
  }

  // --- Navegación entre diapositivas ---
  function goSlide(n) {
    closeBottomSheet();
    if (state.slide === 3 && n !== 3 && window.AutoJobMap) {
      window.AutoJobMap.destroy();
    }
    state.slide = n;
    render();
    const stage = document.getElementById('slideStage');
    if (stage) stage.scrollTop = 0;

    if (n === 3) {
      if (state.browseMode === 'map') loadMapOffers();
      else loadListOffers();
    } else if (n === 5 && !state.tailorResult && !state.tailorLoading) {
      runTailorForSelectedOffer();
    } else if (n === 7 && state.interviewQuestions.length === 0 && !state.interviewLoading) {
      startInterviewSession();
    } else if (n === 8) {
      if (state.hmTab === 'yc' && state.ycCompanies.length === 0 && !state.ycLoading) {
        loadYcCompanies(false);
      } else if (state.hmTab === 'crm' && !state.crmActiveCampaign && !state.crmLoading) {
        loadCrmCampaigns();
      }
    }
  }

  function prevSlide() {
    if (state.sheetOpen) {
      closeBottomSheet();
      return;
    }
    if (state.drawerOpen) {
      closeSettingsDrawer();
      return;
    }
    if (state.slide === 8) { goSlide(2); return; }
    if (state.slide > 1) goSlide(state.slide - 1);
  }

  let bootReadyResolve = null;
  let bootReadyPromise = new Promise((resolve) => { bootReadyResolve = resolve; });

  // --- Carga inicial de perfil, salud y preferencias ---
  async function bootstrap() {
    const savedTheme = localStorage.getItem('autojob_theme') || 'light';
    document.documentElement.setAttribute('data-theme', savedTheme);

    // Render inmediatamente (< 30 ms) para evitar pantalla en blanco mientras se conecta
    render();
    initShareListeners();

    const isNative = window.MobileConfig && window.MobileConfig.isCapacitorNative && window.MobileConfig.isCapacitorNative();
    try {
      if (isNative && !getServerUrl()) {
        // Auto-probe USB adb reverse 127.0.0.1:8931 with short 3.5s timeout
        try {
          const probe = await fetchWithTimeout('http://127.0.0.1:8931/api/health', {}, 3500);
          if (probe.ok) {
            localStorage.setItem('autojob_server_url', 'http://127.0.0.1:8931');
          }
        } catch (_) {}
      }

      try {
        const h = await api('/api/health', {}, 3500);
        state.healthOk = Boolean(h && h.ok);
        state.healthText = state.healthOk ? (h.mode === 'static-catalog' ? 'Catálogo nube (sin PC)' : 'Conectado al servidor') : 'Sin conexión';
        state.serverPromptNeeded = false;
      } catch (e) {
        if (typeof window !== 'undefined' && window.__AUTOJOB_STATIC_BRIDGE__ && getServerUrl() === 'http://127.0.0.1:8931') {
          try { localStorage.removeItem('autojob_server_url'); } catch (_) {}
          try {
            const h2 = await api('/api/health', {}, 3500);
            state.healthOk = Boolean(h2 && h2.ok);
            state.healthText = 'Catálogo nube (sin PC)';
            state.serverPromptNeeded = false;
          } catch (e2) {
            state.healthOk = false;
            state.healthText = e2.message;
          }
        } else {
          state.healthOk = false;
          state.healthText = e.message;
          state.serverPromptNeeded = isNative && !getServerUrl() && !window.__AUTOJOB_STATIC_BRIDGE__;
        }
      }

      if (state.healthOk) {
        try {
          const [profRes, cvRes] = await Promise.all([
            api('/api/profile', {}, 6000),
            api('/api/cv/master', {}, 6000).catch(() => ({ resume: {} })),
          ]);
          state.profile = (profRes && profRes.profile) || {};
          const gateReady = Boolean(profRes && profRes.gate && profRes.gate.ready);
          state.masterResume = (cvRes && cvRes.resume) || {};
          state.stories = Array.isArray(state.masterResume.stories) ? state.masterResume.stories : [];
          const contactName = (state.masterResume.contact && state.masterResume.contact.name) || state.profile.name || '';
          const hasRealName = Boolean(contactName && !String(contactName).includes('[YOUR_'));
          state.hasProfile = gateReady || hasRealName;
          localStorage.setItem('autojob_has_profile', state.hasProfile ? '1' : '0');
          if (state.hasProfile && state.slide === 1) {
            state.slide = 2; // Con CV cargado abre en Portada de 3 caminos
          }
        } catch (_) {}
        api('/api/preferences/dealbreakers', {}, 4000)
          .then(d => { if (d && d.dealbreakers) state.dealbreakers = d.dealbreakers; })
          .catch(() => {});
        api('/api/saved-searches', {}, 4000)
          .then(d => { if (d && Array.isArray(d.searches)) state.savedSearches = d.searches; })
          .catch(() => {});
        api('/api/pipeline/summary', {}, 4000)
          .then(d => {
            if (d && d.ok) {
              state.pipelineSummary = d;
              if (typeof d.new_offers_3d === 'number') {
                state.newOffersCount3d = d.new_offers_3d;
                if (state.slide === 2) render();
              }
            }
          })
          .catch(() => {});
        api('/api/favorites', {}, 4000)
          .then(d => {
            if (d && Array.isArray(d.favorites)) {
              setFavoritesState(d.favorites);
            }
          })
          .catch(() => {
            try {
              const cached = JSON.parse(localStorage.getItem('autojob_favorites') || '[]');
              if (Array.isArray(cached) && cached.length) setFavoritesState(cached);
            } catch (_) {}
          });
        prefetchMapClusters();
      }
    } finally {
      state.booting = false;
      if (bootReadyResolve) {
        bootReadyResolve();
        bootReadyResolve = null;
      }
      render();
    }
  }

  async function prefetchMapClusters() {
    if (state.mapClusters && state.mapClusters.length) return;
    try {
      const data = await api('/api/offers/map?compact=1&limit=0&sort=best_match', {}, 15000);
      const clusters = Array.isArray(data && data.clusters) ? data.clusters : [];
      if (clusters.length) {
        state.mapClusters = clusters;
        state.mapTotalOffers = Number((data && data.total_offers) || 0);
        state.remoteCount = clusters.reduce((acc, c) => acc + Number(c.remote_count || 0), 0);
        if (state.slide === 3 && state.browseMode === 'map') {
          renderSlide3MapRegion();
        }
      }
    } catch (_) {}
  }

  // --- Subida de CV ---
  async function uploadPdfFile(file) {
    if (!file) return;
    if (typeof file.size === 'number' && file.size > 12 * 1024 * 1024) {
      showToast('El PDF supera 12 MB. Usa un archivo más ligero.');
      return;
    }
    state.uploadingCv = true;
    render();
    try {
      const b64 = await new Promise((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => {
          const s = String(r.result || '');
          const idx = s.indexOf(',');
          resolve(idx >= 0 ? s.slice(idx + 1) : s);
        };
        r.onerror = () => reject(new Error('No se pudo leer el PDF.'));
        r.readAsDataURL(file);
      });
      const res = await api('/api/upload-cv', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          filename: file.name || 'cv.pdf',
          data_b64: b64,
          overwrite: true,
          local_only: true,
        }),
      });
      if (res && res.saved) {
        const [profRes, cvRes] = await Promise.all([
          api('/api/profile').catch(() => ({})),
          api('/api/cv/master').catch(() => ({})),
        ]);
        state.profile = (profRes && profRes.profile) || state.profile;
        state.masterResume = (cvRes && cvRes.resume) || state.masterResume;
        state.hasProfile = true;
        localStorage.setItem('autojob_has_profile', '1');
        showToast('Currículum guardado correctamente');
        goSlide(2);
      }
    } catch (e) {
      showToast('Error al subir CV: ' + e.message);
    } finally {
      state.uploadingCv = false;
      render();
    }
  }

  // --- Mapa (Slide 3) y Lista ---
  function parseSearchAndExclude(raw) {
    const tokens = String(raw || '').trim().split(/\s+/).filter(Boolean);
    const keep = [];
    const exclude = [];
    for (const t of tokens) {
      if (t.startsWith('-') && t.length > 1) {
        exclude.push(t.slice(1).toLowerCase());
      } else {
        keep.push(t);
      }
    }
    return { q: keep.join(' '), exclude: exclude.join(',') };
  }

  async function loadMapOffers() {
    state.mapLoading = true;
    state.mapError = '';
    updateMapStatusText(state.mapClusters.length ? 'Actualizando ofertas en el mapa...' : 'Cargando ofertas en el mapa...');
    await bootReadyPromise;
    const params = new URLSearchParams();
    const parsedQ = parseSearchAndExclude(state.searchQuery);
    if (parsedQ.q) params.set('q', parsedQ.q);
    if (parsedQ.exclude) params.set('exclude', parsedQ.exclude);
    if (state.filterSpain) params.set('spain', '1');
    if (state.filterRemote) params.set('remote', '1');
    if (state.filterNewOnly) params.set('new_only', '1');
    if (state.filterNew24h) params.set('new_24h', '1');
    if (state.filterTriage) params.set('triage', state.filterTriage);
    if (state.filterOppType) params.set('opp_type', state.filterOppType);
    if (state.hideNoise) {
      params.set('hide_recruiters', '1');
      params.set('hide_ghosts', '1');
    }
    params.set('compact', '1');
    params.set('limit', '0');
    params.set('sort', 'best_match');

    try {
      const data = await api('/api/offers/map?' + params.toString(), {}, 15000);
      const clusters = Array.isArray(data && data.clusters) ? data.clusters : [];
      state.mapClusters = clusters;
      state.mapTotalOffers = Number((data && data.total_offers) || 0);
      const remCl = clusters.find(c => c.id === 'es-remote' || c.id === 'eu-emea' || c.id === 'global-remote');
      state.remoteCount = clusters.reduce((acc, c) => acc + Number(c.remote_count || 0), 0) || (remCl ? remCl.count : 0);

      renderSlide3MapRegion();
    } catch (e) {
      state.mapError = e.message;
      updateMapStatusText('Sin conexión al servidor · Toca para reintentar');
      const retryBtn = document.getElementById('btnRetryMapPill');
      if (retryBtn) retryBtn.style.display = 'inline-flex';
    } finally {
      state.mapLoading = false;
    }
  }

  function updateMapStatusText(msg) {
    state.mapStatusText = msg;
    const pill = document.getElementById('mapStatusPill');
    if (pill) pill.textContent = msg;
  }

  function isFilterChipActive(id) {
    if (id === 'all') return !state.filterSpain && !state.filterRemote && !state.filterNewOnly && !state.filterNew24h && !state.filterTriage && !state.filterOppType;
    if (id === 'es') return Boolean(state.filterSpain);
    if (id === 'remote') return Boolean(state.filterRemote);
    if (id === 'new3d') return Boolean(state.filterNewOnly);
    if (id === 'new24h') return Boolean(state.filterNew24h);
    if (id === 'match' || id === 'needs_review' || id === 'mismatch') return state.filterTriage === id;
    if (id === 'direct_role' || id === 'freelance_gig') return state.filterOppType === id;
    return false;
  }

  function syncSlide3FilterChips() {
    document.querySelectorAll('[data-filter]').forEach(btn => {
      const active = isFilterChipActive(btn.getAttribute('data-filter'));
      btn.classList.toggle('chip--active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    const bNoise = document.getElementById('btnToggleNoise');
    if (bNoise) {
      bNoise.classList.toggle('chip--active', Boolean(state.hideNoise));
      bNoise.setAttribute('aria-pressed', state.hideNoise ? 'true' : 'false');
    }
  }

  function renderSlide3MapRegion() {
    const mapBox = document.getElementById('offersMapBox');
    if (!mapBox || !window.AutoJobMap) return;
    window.AutoJobMap.mount(mapBox, {
      onSelectCluster: function (meta) {
        openZoneSheet(meta);
      },
      onStatus: function (msg) {
        updateMapStatusText(msg);
      },
    });
    window.AutoJobMap.renderClusters(state.mapClusters, state.mapTotalOffers);
    window.AutoJobMap.invalidate();

    const remBadge = document.getElementById('floatingRemoteCount');
    if (remBadge) remBadge.textContent = `Remoto · ${state.remoteCount}`;
    syncSlide3FilterChips();
  }

  async function openZoneSheet(meta, append = false) {
    if (!meta) return;
    if (append && state.sheetLoadingMore) return;
    const baseCity = (meta.remoteOnly && state.filterSpain) ? 'Remoto en España' : (meta.city || 'Zona');
    state.sheetMode = 'zone';
    state.sheetOpen = true;
    state.sheetMeta = meta;
    if (!append) {
      state.sheetLoading = true;
      state.sheetLoadingMore = false;
      state.sheetOffset = 0;
      state.sheetTotalVisible = Number(meta.count || 0);
      state.sheetTitle = `${baseCity} · ${meta.count || ''} ofertas`;
      state.sheetOffers = [];
    } else {
      state.sheetLoadingMore = true;
    }
    renderBottomSheet();

    const params = new URLSearchParams();
    const parsedQ = parseSearchAndExclude(state.searchQuery);
    if (parsedQ.q) params.set('q', parsedQ.q);
    if (parsedQ.exclude) params.set('exclude', parsedQ.exclude);
    if (state.filterSpain) params.set('spain', '1');
    if (state.filterNewOnly) params.set('new_only', '1');
    if (meta.remoteOnly || state.filterRemote) {
      params.set('remote', '1');
    } else if (meta.hubIds && meta.hubIds.length) {
      params.set('hub_id', meta.hubIds.join(','));
    } else if (meta.hubId) {
      params.set('hub_id', meta.hubId);
    }
    if (state.hideNoise) {
      params.set('hide_recruiters', '1');
      params.set('hide_ghosts', '1');
    }
    params.set('compact', '1');
    params.set('limit', '50');
    params.set('offset', String(state.sheetOffset));
    params.set('sort', 'best_match');

    try {
      const data = await api('/api/offers/map?' + params.toString());
      const list = Array.isArray(data && data.offers) ? data.offers : [];
      const seen = new Set(state.sheetOffers.map(offerFavKey).filter(Boolean));
      const next = append ? state.sheetOffers.slice() : [];
      for (const item of list) {
        const k = offerFavKey(item);
        if (k && seen.has(k)) continue;
        if (k) seen.add(k);
        next.push(item);
      }
      state.sheetOffers = next;
      state.sheetOffset += list.length;
      state.sheetTotalVisible = Number(
        (data && data.visible_offers_count != null) ? data.visible_offers_count : state.sheetOffers.length
      );
      state.sheetTitle = `${baseCity} · ${state.sheetTotalVisible.toLocaleString('es-ES')} ofertas`;
    } catch (e) {
      showToast('Error cargando ofertas de zona: ' + e.message);
    } finally {
      state.sheetLoading = false;
      state.sheetLoadingMore = false;
      renderBottomSheet();
    }
  }

  function closeBottomSheet() {
    state.sheetOpen = false;
    const el = document.getElementById('bottomSheet');
    if (el) el.classList.remove('open');
  }

  async function loadListOffers(append = false) {
    if (append && state.listLoadingMore) return;
    if (!append) {
      state.listOffers = [];
      state.listOffset = 0;
      state.listVisibleCount = 25;
      state.listTotalFiltered = 0;
      state.listLoadingMore = false;
      state.mapLoading = true;
    } else {
      state.listLoadingMore = true;
    }
    render();
    await bootReadyPromise;
    const params = new URLSearchParams();
    const parsedQ = parseSearchAndExclude(state.searchQuery);
    if (parsedQ.q) params.set('q', parsedQ.q);
    if (parsedQ.exclude) params.set('exclude', parsedQ.exclude);
    if (state.filterSpain) params.set('spain', '1');
    if (state.filterRemote) params.set('remote', '1');
    if (state.filterNewOnly) params.set('new_only', '1');
    if (state.filterNew24h) params.set('new_24h', '1');
    if (state.filterTriage) params.set('triage', state.filterTriage);
    if (state.filterOppType) params.set('opp_type', state.filterOppType);
    if (state.hideNoise) {
      params.set('hide_recruiters', '1');
      params.set('hide_ghosts', '1');
    }
    params.set('limit', '60');
    params.set('offset', String(state.listOffset));
    try {
      const data = await api('/api/offers?' + params.toString());
      const batch = Array.isArray(data && data.offers) ? data.offers : [];
      state.listTotalFiltered = Number((data && data.total_filtered != null) ? data.total_filtered : batch.length);
      state.listOffset += batch.length;
      if (append) {
        const seen = new Set(state.listOffers.map(offerFavKey).filter(Boolean));
        const merged = state.listOffers.slice();
        for (const item of batch) {
          const k = offerFavKey(item);
          if (k && seen.has(k)) continue;
          if (k) seen.add(k);
          merged.push(item);
        }
        state.listOffers = merged;
      } else {
        state.listOffers = batch;
      }
      if (data && typeof data.new_count_3d === 'number') state.newOffersCount3d = data.new_count_3d;
    } catch (e) {
      showToast('Error cargando lista: ' + e.message);
    } finally {
      state.mapLoading = false;
      state.listLoadingMore = false;
      render();
    }
  }

  // --- Favoritos ---
  function offerFavKey(offer) {
    if (!offer) return '';
    return String(offer.key || offer.url || '').trim();
  }

  function isFavorite(offer) {
    const k = offerFavKey(offer);
    return Boolean(k && state.favoriteKeys.has(k));
  }

  function updateTopbarFavBtn() {
    const btn = document.getElementById('favoritesBtn');
    if (!btn) return;
    const count = state.favorites.length;
    btn.style.color = count ? 'var(--accent)' : '';
    btn.setAttribute('aria-label', count ? `Mis favoritos (${count})` : 'Mis favoritos');
    btn.innerHTML = I.svg(count ? 'heartFilled' : 'heart', '', 20)
      + (count ? `<span class="icon-btn-badge">${count > 99 ? '99+' : count}</span>` : '');
  }

  function setFavoritesState(list) {
    const clean = Array.isArray(list) ? list : [];
    state.favorites = clean;
    state.favoriteKeys = new Set(clean.map(offerFavKey).filter(Boolean));
    try { localStorage.setItem('autojob_favorites', JSON.stringify(clean.slice(0, 60))); } catch (_) {}
    updateTopbarFavBtn();
  }

  function persistDismissedKeys() {
    try {
      const arr = Array.from(state.dismissedKeys).slice(-500);
      localStorage.setItem('autojob_dismissed_offers', JSON.stringify(arr));
    } catch (_) {}
  }

  function dismissOffer(offer) {
    const k = offerFavKey(offer);
    if (!k) return;
    state.dismissedKeys.add(k);
    persistDismissedKeys();
    api('/api/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ label: 'dismissed', offer }),
    }).catch(() => {});
    showToast('Oferta descartada');
    render();
  }

  function resetDismissedOffers() {
    state.dismissedKeys.clear();
    persistDismissedKeys();
    showToast('Ofertas descartadas restauradas');
    render();
  }

  function getVisibleListOffers() {
    return (state.listOffers || []).filter(o => {
      const k = offerFavKey(o);
      if (!k) return true;
      return !state.dismissedKeys.has(k) && !state.favoriteKeys.has(k);
    });
  }

  async function toggleFavoriteOffer(offer) {
    const k = offerFavKey(offer);
    if (!k) {
      showToast('Esta oferta no tiene identificador para guardar.');
      return;
    }
    try {
      const res = await api('/api/favorites/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key: k, offer }),
      });
      if (res && res.ok) {
        setFavoritesState(res.favorites || []);
        if (state.sheetOpen && state.sheetMode === 'favorites') {
          state.sheetOffers = state.favorites.slice();
          state.sheetTitle = `Mis favoritos · ${state.favorites.length}`;
        }
        showToast(res.favorited ? 'Guardada en favoritos' : 'Quitada de favoritos');
        render();
        if (state.sheetOpen) renderBottomSheet();
        if (state.drawerOpen) renderDrawer();
      }
    } catch (e) {
      showToast('No pude actualizar favoritos: ' + e.message);
    }
  }

  function openFavoritesSheet() {
    state.sheetMode = 'favorites';
    state.sheetOpen = true;
    state.sheetLoading = false;
    state.sheetOffers = state.favorites.slice();
    state.sheetTitle = `Mis favoritos · ${state.favorites.length}`;
    renderBottomSheet();
  }

  async function checkFavoriteLinksNow() {
    if (!state.favorites.length || state.checkingFavLinks) return;
    state.checkingFavLinks = true;
    renderBottomSheet();
    try {
      const res = await api('/api/favorites/check', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }, 45000);
      if (res && Array.isArray(res.favorites)) {
        setFavoritesState(res.favorites);
        state.sheetOffers = state.favorites.slice();
        showToast(`Enlaces revisados: ${res.live || 0} activas, ${res.closed || 0} caducadas`);
      }
    } catch (e) {
      showToast('No pude comprobar enlaces: ' + e.message);
    } finally {
      state.checkingFavLinks = false;
      renderBottomSheet();
    }
  }

  async function pruneClosedFavoritesNow() {
    try {
      const res = await api('/api/favorites/prune', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      if (res && Array.isArray(res.favorites)) {
        setFavoritesState(res.favorites);
        state.sheetOffers = state.favorites.slice();
        state.sheetTitle = `Mis favoritos · ${state.favorites.length}`;
        showToast(`Eliminadas ${res.removed || 0} ofertas caducadas`);
        renderBottomSheet();
      }
    } catch (e) {
      showToast('Error limpiando caducadas: ' + e.message);
    }
  }

  async function saveCurrentSearchPreset() {
    const qVal = state.searchQuery.trim();
    const parts = [];
    if (qVal) parts.push(qVal);
    if (state.filterSpain) parts.push('España');
    if (state.filterRemote) parts.push('Remoto');
    if (state.hideNoise) parts.push('Directo');
    if (!parts.length) {
      showToast('Escribe una búsqueda o activa un filtro primero.');
      return;
    }
    const name = parts.join(' · ').slice(0, 42);
    const payloadStr = JSON.stringify({
      q: qVal,
      spain: Boolean(state.filterSpain),
      remote: Boolean(state.filterRemote),
      hideNoise: Boolean(state.hideNoise),
    });
    try {
      const res = await api('/api/saved-searches', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, query: payloadStr }),
      });
      if (res && res.search) {
        state.savedSearches = state.savedSearches.concat([res.search]);
        showToast('Búsqueda guardada: ' + name);
        render();
      }
    } catch (e) {
      showToast(e.message);
    }
  }

  function applySavedSearchPreset(entry) {
    if (!entry) return;
    let parsed = null;
    try {
      if (String(entry.query || '').trim().startsWith('{')) parsed = JSON.parse(entry.query);
    } catch (_) {}
    if (parsed && typeof parsed === 'object') {
      state.searchQuery = String(parsed.q || '');
      state.filterSpain = Boolean(parsed.spain);
      state.filterRemote = Boolean(parsed.remote);
      state.hideNoise = Boolean(parsed.hideNoise);
    } else {
      state.searchQuery = String(entry.query || '');
    }
    render();
    if (state.browseMode === 'map') loadMapOffers();
    else loadListOffers();
  }

  async function deleteSavedSearchPreset(id) {
    try {
      await api('/api/saved-searches/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id }),
      });
      state.savedSearches = state.savedSearches.filter(s => s.id !== id);
      render();
    } catch (e) {
      showToast('Error borrando búsqueda: ' + e.message);
    }
  }

  // --- Selección de oferta y Slide 4 (Match) ---
  async function selectOfferAndInspect(offer, queue, idx) {
    closeBottomSheet();
    if (Array.isArray(queue) && queue.length) {
      state.inspectQueue = queue;
      state.inspectIndex = typeof idx === 'number' ? idx : queue.indexOf(offer);
    } else {
      state.inspectQueue = [];
      state.inspectIndex = -1;
    }
    state.selectedOffer = offer;
    state.confirmedSkills = new Set();
    state.describeData = null;
    state.descExpanded = false;
    state.tailorResult = null;
    state.tailorError = '';
    state.interviewQuestions = [];
    state.interviewEval = null;
    state.dmData = null;
    state.permFirst = '';
    state.permLast = '';
    state.permDomain = '';
    state.permResults = [];
    state.followupsOpen = false;
    state.followupsList = [];
    state.describeLoading = true;
    goSlide(4);

    try {
      if (offer.key) {
        const desc = await api('/api/offers/describe?key=' + encodeURIComponent(offer.key));
        if (desc && desc.ok) {
          state.describeData = desc;
          if (desc.offer) state.selectedOffer = Object.assign({}, offer, desc.offer);
        }
      }
    } catch (_) {
      // Fall back gracefully to offer metadata already in memory
    } finally {
      state.describeLoading = false;
      render();
    }
  }

  async function inspectLinkedInInput(rawText) {
    const clean = String(rawText || '').trim();
    if (!clean) {
      showToast('Pega primero el enlace o texto de la oferta');
      return;
    }
    state.describeLoading = true;
    state.selectedOffer = { title: 'Analizando oferta...', company: '', url: clean };
    state.confirmedSkills = new Set();
    state.descExpanded = false;
    state.tailorResult = null;
    goSlide(4);

    try {
      const res = await api('/api/linkedin/inspect', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url_or_text: clean }),
      });
      if (res && res.job) {
        state.selectedOffer = res.job;
        state.describeData = {
          ok: true,
          offer: res.job,
          keyword_scan: res.job.keyword_scan || null,
          classification: res.job.classification || null,
          company_intel: res.job.company_intel || null,
        };
        if (journey) {
          journey.startJourney('linkedin_share', { offer: res.job }, 1);
        }
      }
    } catch (e) {
      showToast('No se pudo leer el enlace: ' + e.message);
      goSlide(2);
    } finally {
      state.describeLoading = false;
      render();
    }
  }

  // --- Slide 5: Adaptar CV y compilar PDF ---
  async function runTailorForSelectedOffer(fallbackRenderOnly) {
    if (!state.selectedOffer) return;
    state.tailorLoading = true;
    state.tailorError = '';
    render();

    const confirmed = Array.from(state.confirmedSkills);
    const ks = (state.describeData && state.describeData.keyword_scan) || {};
    const gapAll = Array.isArray(ks.gap_skills) ? ks.gap_skills : (state.selectedOffer.gap_skills || []);
    const forbidden = gapAll.filter(s => !state.confirmedSkills.has(s));

    try {
      let res;
      if (fallbackRenderOnly) {
        res = await api('/api/cv/render', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            template_id: state.templateId,
            job_title: state.selectedOffer.title || '',
            job_description: state.selectedOffer.description || '',
            mask_contact: state.maskContact,
          }),
        });
      } else {
        res = await api('/api/cv/tailor', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            job: state.selectedOffer,
            confirmed_skills: confirmed,
            forbidden_skills: forbidden,
            template_id: state.templateId,
          }),
        });
      }
      state.tailorResult = res;
      state.pitchText = '';
    } catch (e) {
      state.tailorError = e.message;
    } finally {
      state.tailorLoading = false;
      render();
    }
  }

  async function switchTemplateAndRender(tid) {
    state.templateId = tid;
    state.tailorLoading = true;
    render();
    try {
      const res = await api('/api/cv/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          template_id: tid,
          job_title: (state.selectedOffer && state.selectedOffer.title) || '',
          job_description: (state.selectedOffer && state.selectedOffer.description) || '',
          mask_contact: state.maskContact,
        }),
      });
      if (res && res.ok) {
        state.tailorResult = Object.assign({}, state.tailorResult || {}, res);
        showToast('Estilo actualizado');
      }
    } catch (e) {
      showToast('Error cambiando estilo: ' + e.message);
    } finally {
      state.tailorLoading = false;
      render();
    }
  }

  async function undoTailoredCv() {
    state.tailorLoading = true;
    render();
    try {
      const res = await api('/api/cv/undo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ template_id: state.templateId }),
      });
      if (res && res.ok) {
        state.tailorResult = res;
        showToast('Versión anterior del CV restaurada');
      }
    } catch (e) {
      showToast(e.message);
    } finally {
      state.tailorLoading = false;
      render();
    }
  }

  async function saveStoriesFromSlide1() {
    const tInp = document.getElementById('storyTitleInput');
    const aInp = document.getElementById('storyActionInput');
    const mInp = document.getElementById('storyMetricInput');
    const title = tInp ? tInp.value.trim() : '';
    const action = aInp ? aInp.value.trim() : '';
    const metric = mInp ? mInp.value.trim() : '';
    if (!title && !action) {
      showToast('Escribe brevemente qué hiciste');
      return;
    }
    state.storiesSaving = true;
    render();
    try {
      const next = [{ id: 'story-1', title: title || 'Logro destacado', challenge: '', action, metric, skills: [] }]
        .concat((state.stories || []).slice(1));
      const res = await api('/api/cv/stories', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ stories: next }),
      });
      if (res && res.ok) {
        state.stories = res.stories || next;
        state.storiesOpen = false;
        showToast('Logro real guardado para tu CV');
      }
    } catch (e) {
      showToast('Error guardando logro: ' + e.message);
    } finally {
      state.storiesSaving = false;
      render();
    }
  }

  async function loadProofOfWorkPitch(copyToClipboard, customTone) {
    if (!state.selectedOffer) return;
    if (customTone) state.pitchTone = customTone;
    state.pitchLoading = true;
    render();
    try {
      const endpoint = (state.selectedOffer && state.selectedOffer.opportunity_type === 'freelance_gig')
        ? '/api/outreach/freelance-proposal'
        : '/api/outreach/pitch';
      const res = await api(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ offer: state.selectedOffer, language: 'es', tone: state.pitchTone, use_ai: false }),
      });
      const generated = (res && (res.pitch || res.proposal)) || '';
      if (generated) {
        state.pitchText = generated;
        if (copyToClipboard && navigator.clipboard && navigator.clipboard.writeText) {
          try {
            await navigator.clipboard.writeText(generated);
            showToast('Mensaje corto copiado');
          } catch (_) {
            showToast('Mensaje generado');
          }
        }
      }
    } catch (e) {
      showToast('No pude generar el mensaje: ' + e.message);
    } finally {
      state.pitchLoading = false;
      render();
    }
  }

  async function loadNegotiationPlaybook() {
    if (!state.selectedOffer) return;
    state.negotiationLoading = true;
    render();
    try {
      const res = await api('/api/interview/negotiation', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ offer: state.selectedOffer }),
      });
      if (res && res.ok) state.negotiationData = res;
    } catch (e) {
      showToast('Error preparando negociación: ' + e.message);
    } finally {
      state.negotiationLoading = false;
      render();
    }
  }

  async function compareFavoritesNow() {
    if (!state.sheetOffers || state.sheetOffers.length < 2) return;
    try {
      const res = await api('/api/offers/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ offers: state.sheetOffers.slice(0, 4) }),
      });
      if (res && res.ok) {
        state.compareResult = res;
        renderBottomSheet();
      }
    } catch (e) {
      showToast('Error comparando ofertas: ' + e.message);
    }
  }

  async function resolveOfferDecisionMaker() {
    if (!state.selectedOffer || state.dmLoading) return;
    state.dmLoading = true;
    render();
    try {
      const res = await api('/api/offers/decision-maker', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ offer: state.selectedOffer }),
      }, 20000);
      if (res && res.ok) {
        state.dmData = res;
        if (res.domain && !state.permDomain) state.permDomain = res.domain;
        const people = res.extracted_people || [];
        if (people.length && people[0].name && !people[0].name.startsWith('@') && !state.permFirst) {
          const parts = String(people[0].name).trim().split(/\s+/);
          state.permFirst = parts[0] || '';
          state.permLast = parts.slice(1).join(' ');
        }
      }
    } catch (e) {
      showToast('No pude analizar el responsable: ' + e.message);
    } finally {
      state.dmLoading = false;
      render();
    }
  }

  async function permutateDecisionMakerEmail() {
    const first = String(state.permFirst || '').trim();
    const dom = String(state.permDomain || (state.dmData && state.dmData.domain) || '').trim();
    if (!first || !dom) {
      showToast('Indica al menos nombre y dominio de la empresa');
      return;
    }
    state.permLoading = true;
    render();
    try {
      const res = await api('/api/contacts/permutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          first_name: first,
          last_name: String(state.permLast || '').trim(),
          domain: dom,
          verify_mailbox: true,
        }),
      }, 15000);
      if (res && res.ok) {
        state.permResults = Array.isArray(res.candidates) ? res.candidates : [];
      }
    } catch (e) {
      showToast('Error generando emails: ' + e.message);
    } finally {
      state.permLoading = false;
      render();
    }
  }

  async function loadOfferFollowups(toEmail) {
    if (!state.selectedOffer || state.followupsLoading) return;
    state.followupsOpen = true;
    state.followupsLoading = true;
    render();
    try {
      const recip = [state.permFirst, state.permLast].filter(Boolean).join(' ').trim();
      const res = await api('/api/outreach/followups', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          offer: state.selectedOffer,
          recipient_name: recip,
          to_email: toEmail || (state.permResults[0] && state.permResults[0].email) || '',
          language: 'es',
        }),
      });
      if (res && res.ok && Array.isArray(res.followups)) {
        state.followupsList = res.followups;
      }
    } catch (e) {
      showToast('Error preparando seguimientos: ' + e.message);
    } finally {
      state.followupsLoading = false;
      render();
    }
  }

  // --- Slide 6: Registrar envío ---
  async function markApplicationSentAndPrepareInterview() {
    const off = state.selectedOffer || {};
    if (off.company) {
      try {
        await api('/api/tracker/transition', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            company: off.company,
            role: off.title || 'Puesto',
            to_status: 'applied',
            force: true,
            note: off.url || '',
            snapshot: {
              title: off.title || '',
              url: off.url || '',
              location: off.hiring_jurisdiction || off.location || '',
              salary: off.salary || null,
              description: off.description || '',
              pdf_relpath: (state.tailorResult && state.tailorResult.pdf_relpath) || '',
            },
          }),
        });
      } catch (_) {}
    }
    showToast('Candidatura y copia guardadas');
    goSlide(7);
  }

  // --- Slide 7: Entrevista STAR ---
  async function startInterviewSession() {
    const off = state.selectedOffer || { company: 'Empresa', title: 'Puesto' };
    state.interviewLoading = true;
    state.interviewEval = null;
    state.interviewIdx = 0;
    render();
    try {
      const res = await api('/api/interview/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          company: off.company || 'Empresa',
          role: off.title || 'Puesto',
          description: off.description || '',
          skills: off.skills || [],
          count: 5,
          language: 'es',
          use_ai: true,
        }),
      });
      if (res && res.session) {
        state.interviewSlug = res.slug || res.session.slug || '';
        state.interviewQuestions = res.session.questions || [];
      }
    } catch (e) {
      showToast('No se pudieron cargar preguntas: ' + e.message);
    } finally {
      state.interviewLoading = false;
      render();
    }
  }

  async function evaluateInterviewAnswer() {
    const q = state.interviewQuestions[state.interviewIdx];
    const ans = state.interviewAnswer.trim();
    if (!q || !ans) {
      showToast('Escribe o dicta primero una respuesta');
      return;
    }
    state.interviewEvalLoading = true;
    render();
    try {
      const res = await api('/api/interview/evaluate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          slug: state.interviewSlug,
          question_id: q.id || ('q' + (state.interviewIdx + 1)),
          question: q.question || '',
          target_keywords: q.target_keywords || [],
          answer: ans,
          language: 'es',
          use_ai: true,
        }),
      });
      if (res && res.evaluation) {
        state.interviewEval = res.evaluation;
      }
    } catch (e) {
      showToast('Error evaluando respuesta: ' + e.message);
    } finally {
      state.interviewEvalLoading = false;
      render();
    }
  }

  function dictateVoice() {
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Rec) {
      showToast('Dictado no disponible en este navegador; escribe tu respuesta.');
      return;
    }
    const rec = new Rec();
    rec.lang = 'es-ES';
    rec.interimResults = false;
    state.recordingVoice = true;
    render();
    rec.onresult = (ev) => {
      const spoken = ev.results && ev.results[0] && ev.results[0][0] ? ev.results[0][0].transcript : '';
      if (spoken) {
        state.interviewAnswer = (state.interviewAnswer ? state.interviewAnswer + ' ' : '') + spoken;
      }
    };
    rec.onerror = () => {
      state.recordingVoice = false;
      render();
    };
    rec.onend = () => {
      state.recordingVoice = false;
      render();
    };
    rec.start();
  }

  async function loadInterviewQuestionsForMode(customMode) {
    const off = state.selectedOffer || {};
    const mode = customMode || state.interviewMode || (off.opportunity_type === 'freelance_gig' ? 'client_discovery' : 'technical');
    state.interviewMode = mode;
    if (mode === 'flashcards') {
      await loadDueFlashcards();
      return;
    }
    if (mode === 'system_design') {
      await loadSystemDesignCards();
      return;
    }
    if (mode === 'company_coding') {
      await loadCompanyCoding();
      return;
    }
    state.interviewLoading = true;
    state.interviewEval = null;
    state.interviewIdx = 0;
    render();
    try {
      const res = await api('/api/interview/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          company: off.company || 'Empresa',
          role: off.title || 'Puesto',
          description: off.description || '',
          skills: off.skills || [],
          mode,
          count: 5,
          language: 'es',
          use_ai: true,
        }),
      });
      const qsRes = res && ((res.session && res.session.questions) || res.questions);
      if (qsRes && qsRes.length) {
        state.interviewQuestions = qsRes;
        state.interviewSlug = res.slug || '';
      }
    } catch (e) {
      showToast('No pude preparar las preguntas: ' + e.message);
    } finally {
      state.interviewLoading = false;
      render();
    }
  }

  function speakTextAsync(text) {
    return new Promise((resolve) => {
      if (typeof window === 'undefined' || !window.speechSynthesis || !text) {
        resolve();
        return;
      }
      try {
        window.speechSynthesis.cancel();
        const utt = new SpeechSynthesisUtterance(String(text));
        utt.lang = 'es-ES';
        utt.rate = 1.02;
        utt.onend = () => resolve();
        utt.onerror = () => resolve();
        window.speechSynthesis.speak(utt);
      } catch (_) {
        resolve();
      }
    });
  }

  function listenOnceAsync() {
    return new Promise((resolve) => {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {
        resolve('');
        return;
      }
      const rec = new SR();
      rec.lang = 'es-ES';
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      let transcript = '';
      rec.onresult = (ev) => {
        transcript = ev.results && ev.results[0] && ev.results[0][0] ? ev.results[0][0].transcript : '';
      };
      rec.onerror = () => resolve(transcript);
      rec.onend = () => resolve(transcript);
      try {
        rec.start();
      } catch (_) {
        resolve('');
      }
    });
  }

  function stopWalkVoiceMode() {
    state.walkModeActive = false;
    state.walkModeStep = 'idle';
    state.recordingVoice = false;
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      try { window.speechSynthesis.cancel(); } catch (_) {}
    }
    render();
  }

  async function startWalkVoiceMode() {
    if (state.walkModeActive) {
      stopWalkVoiceMode();
      return;
    }
    const qs = state.interviewQuestions || [];
    if (!qs.length) {
      await loadInterviewQuestionsForMode(state.interviewMode);
    }
    state.walkModeActive = true;
    while (state.walkModeActive && (state.interviewQuestions || []).length) {
      const q = state.interviewQuestions[state.interviewIdx % state.interviewQuestions.length];
      state.walkModeStep = 'speaking_q';
      render();
      await speakTextAsync(q ? q.question : '');
      if (!state.walkModeActive) break;

      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {
        showToast('Reconocimiento de voz no disponible en este navegador; usa el cuadro de texto.');
        stopWalkVoiceMode();
        break;
      }
      state.walkModeStep = 'listening';
      state.recordingVoice = true;
      render();
      const spoken = await listenOnceAsync();
      state.recordingVoice = false;
      if (!state.walkModeActive) break;
      if (!spoken || !spoken.trim()) {
        showToast('No detecté voz. Pulsa Empezar para reintentar.');
        stopWalkVoiceMode();
        break;
      }
      // Context Gate (from TIO-InterviewAssistant): skip short ambient filler before evaluating
      const fillerRe = /^(ok|okay|yes|yeah|vale|si|sí|claro|exacto|perfecto|entiendo|eh|mm+)[.!?\s]*$/i;
      const wordCount = spoken.trim().split(/\s+/).filter(Boolean).length;
      if (fillerRe.test(spoken.trim()) || wordCount < 4) {
        showToast('Ruido/muletilla ignorada; responde con más detalle.');
        continue;
      }
      state.interviewAnswer = spoken.trim();
      state.walkModeStep = 'evaluating';
      render();
      try {
        const res = await api('/api/interview/evaluate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            slug: state.interviewSlug || '',
            question_id: (q && q.id) || 'q1',
            question: (q && q.question) || '',
            answer: state.interviewAnswer,
            language: 'es',
            use_ai: false,
          }),
        });
        if (res && res.evaluation) {
          state.interviewEval = res.evaluation;
          const tips = Array.isArray(res.evaluation.tips) ? res.evaluation.tips : [];
          const fbSpoken = `Nota ${Math.round(res.evaluation.total_score || 0)} sobre 100. ${tips[0] || res.evaluation.ai_feedback || ''}`;
          state.walkModeStep = 'speaking_fb';
          render();
          await speakTextAsync(fbSpoken);
        }
      } catch (_) {}
      if (!state.walkModeActive) break;
      state.interviewIdx = (state.interviewIdx + 1) % state.interviewQuestions.length;
      state.interviewAnswer = '';
    }
    stopWalkVoiceMode();
  }

  async function loadMarketReality() {
    const p = new URLSearchParams();
    if (state.marketCalcRemote) p.set('remote', '1');
    if (state.marketCalcSpain) p.set('spain', '1');
    if (state.marketCalcMinSal > 0) p.set('min_salary', String(state.marketCalcMinSal));
    try {
      const res = await api('/api/market/reality?' + p.toString());
      if (res && res.ok) {
        state.marketReality = res;
        render();
      }
    } catch (e) {
      showToast('Error calculando mercado: ' + e.message);
    }
  }

  async function loadDueFlashcards() {
    state.flashLoading = true;
    state.flashChoice = null;
    render();
    try {
      const off = state.selectedOffer || {};
      const ks = (state.describeData && state.describeData.keyword_scan) || {};
      const sk = (ks.gap_skills && ks.gap_skills.length ? ks.gap_skills : (off.skills || [])).slice(0, 6);
      const q = sk.length ? ('?skills=' + encodeURIComponent(sk.join(','))) : '';
      const res = await api('/api/flashcards/due' + q);
      if (res && res.ok) {
        state.flashcards = Array.isArray(res.cards) ? res.cards : [];
        state.flashIdx = 0;
        state.flashStreak = Number(res.streak_days || 0);
        state.flashStats = res.stats || null;
      }
    } catch (e) {
      showToast('No pude cargar flashcards: ' + e.message);
    } finally {
      state.flashLoading = false;
      render();
    }
  }

  async function answerFlashcard(optIdx) {
    const cards = state.flashcards || [];
    const c = cards[state.flashIdx % Math.max(1, cards.length)];
    if (!c || state.flashChoice !== null) return;
    state.flashChoice = optIdx;
    const isCorrect = Number(optIdx) === Number(c.correct_index);
    render();
    try {
      const res = await api('/api/flashcards/answer', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ card_id: c.id, correct: isCorrect }),
      });
      if (res && res.ok) state.flashStreak = Number(res.streak_days || state.flashStreak);
    } catch (_) {}
  }

  async function loadSystemDesignCards(customQuery) {
    if (typeof customQuery === 'string') state.sdQuery = customQuery;
    state.sdLoading = true;
    render();
    try {
      const off = state.selectedOffer || {};
      const p = new URLSearchParams();
      if (state.sdQuery.trim()) p.set('q', state.sdQuery.trim());
      if (off.company) p.set('company', off.company);
      p.set('limit', '5');
      const res = await api('/api/interview/system-design?' + p.toString());
      if (res && res.ok) {
        state.sdCards = Array.isArray(res.cards) ? res.cards : [];
        state.sdTotal = Number(res.total_kb || 0);
      }
    } catch (e) {
      showToast('Error cargando System Design: ' + e.message);
    } finally {
      state.sdLoading = false;
      render();
    }
  }

  async function loadCompanyCoding(customCompany) {
    const off = state.selectedOffer || {};
    if (typeof customCompany === 'string') {
      state.lcCompany = customCompany;
    } else if (!state.lcCompany && off.company) {
      state.lcCompany = off.company;
    }
    state.lcLoading = true;
    render();
    try {
      const p = new URLSearchParams();
      if (state.lcCompany.trim()) p.set('company', state.lcCompany.trim());
      p.set('limit', '8');
      const res = await api('/api/interview/company-coding?' + p.toString());
      if (res && res.ok) {
        state.lcAvailable = res.available !== false;
        state.lcMatched = res.matched_company || '';
        state.lcWindow = res.window || '';
        state.lcTotalCompanies = Number(res.total_companies || 0);
        state.lcProblems = Array.isArray(res.problems) ? res.problems : [];
        state.lcHint = res.hint || '';
      }
    } catch (e) {
      showToast('Error cargando Coding por empresa: ' + e.message);
    } finally {
      state.lcLoading = false;
      render();
    }
  }

  async function downloadAutofillProfile() {
    try {
      const res = await api('/api/profile/export-autofill');
      if (res && res.ok && res.profile) {
        const blob = new Blob([JSON.stringify(res.profile, null, 2)], { type: 'application/json;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = res.filename || 'autojob-autofill-profile.json';
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        showToast('Perfil JSON para job-autofill descargado');
      }
    } catch (e) {
      showToast('Error exportando perfil Autofill: ' + e.message);
    }
  }

  async function downloadPortfolioHtml() {
    try {
      const res = await api('/api/portfolio/export');
      if (res && res.ok && res.html) {
        const blob = new Blob([res.html], { type: 'text/html;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = res.filename || 'portfolio.html';
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        showToast('Portfolio HTML descargado');
      }
    } catch (e) {
      showToast('Error exportando portfolio: ' + e.message);
    }
  }

  function parseNaturalSearch(raw) {
    let text = String(raw || '').trim();
    let changedFilter = false;
    if (/\b(sin\s+consultoras?|sin\s+intermediarios|no\s+recruiters)\b/i.test(text)) {
      state.hideNoise = true;
      text = text.replace(/\b(sin\s+consultoras?|sin\s+intermediarios|no\s+recruiters)\b/ig, ' ');
      changedFilter = true;
    }
    if (/\b(espa[ñn]a|spain)\b/i.test(text)) {
      state.filterSpain = true;
      text = text.replace(/\b(espa[ñn]a|spain)\b/ig, ' ');
      changedFilter = true;
    }
    if (/\b(remoto|remote|teletrabajo)\b/i.test(text)) {
      state.filterRemote = true;
      text = text.replace(/\b(remoto|remote|teletrabajo)\b/ig, ' ');
      changedFilter = true;
    }
    // Convert "sin <palabra>" into "-<palabra>" exclusion syntax
    text = text.replace(/\bsin\s+([a-zA-Z0-9_+#.-]+)/ig, '-$1');
    text = text.replace(/\b(en|con|de|para|trabajos?|ofertas?|puestos?)\b/ig, ' ');
    text = text.replace(/\s+/g, ' ').trim();
    return { cleanedQuery: text, changedFilter };
  }

  function dictateSearchQuery() {
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Rec) {
      showToast('Búsqueda por voz no disponible en este navegador');
      return;
    }
    const rec = new Rec();
    rec.lang = 'es-ES';
    rec.interimResults = false;
    showToast('Escuchando búsqueda...');
    rec.onresult = (ev) => {
      const spoken = ev.results && ev.results[0] && ev.results[0][0] ? ev.results[0][0].transcript : '';
      if (!spoken) return;
      const parsed = parseNaturalSearch(spoken);
      state.searchQuery = parsed.cleanedQuery;
      syncSlide3FilterChips();
      if (state.browseMode === 'map') loadMapOffers();
      else loadListOffers();
    };
    rec.onerror = () => showToast('No se pudo capturar la voz');
    rec.start();
  }

  function downloadInterviewIcs() {
    const off = state.selectedOffer || {};
    const title = String(off.title || 'Entrevista técnica').replace(/[\r\n,;]+/g, ' ').trim();
    const company = String(off.company || 'Empresa').replace(/[\r\n,;]+/g, ' ').trim();
    const url = String(off.url || '').trim();
    const start = new Date(Date.now() + 24 * 60 * 60 * 1000);
    start.setHours(10, 0, 0, 0);
    const end = new Date(start.getTime() + 45 * 60 * 1000);
    const fmt = (d) => d.toISOString().replace(/[-:]/g, '').split('.')[0] + 'Z';
    const uid = 'autojob-' + Date.now() + '@autojob.local';
    const ics = [
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//AutoJob//Interview Prep//ES',
      'BEGIN:VEVENT',
      'UID:' + uid,
      'DTSTAMP:' + fmt(new Date()),
      'DTSTART:' + fmt(start),
      'DTEND:' + fmt(end),
      'SUMMARY:Entrevista ' + company + ' - ' + title,
      'DESCRIPTION:' + ('Preparación de entrevista con AutoJob' + (url ? '\\nOferta: ' + url : '')),
      'END:VEVENT',
      'END:VCALENDAR',
    ].join('\r\n');
    const blob = new Blob([ics], { type: 'text/calendar;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = 'entrevista-' + company.toLowerCase().replace(/[^a-z0-9]+/g, '-') + '.ics';
    document.body.appendChild(link);
    link.click();
    setTimeout(() => {
      URL.revokeObjectURL(link.href);
      link.remove();
    }, 100);
    showToast('Evento descargado para tu calendario (.ics)');
  }

  // --- Slide 8: Mercado Oculto (Espontáneas) ---
  async function previewHiddenMarket() {
    state.hmPreviewLoading = true;
    render();
    try {
      const res = await api('/api/campaigns/preview-market', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          role_title: state.hmRole,
          city: state.hmCity,
          radius_km: 50,
          language: 'es',
        }),
      });
      state.hmCompanies = (res && res.companies) || [];
    } catch (e) {
      showToast('Error buscando empresas: ' + e.message);
    } finally {
      state.hmPreviewLoading = false;
      render();
    }
  }

  async function createHiddenMarketDrafts() {
    state.hmPreviewLoading = true;
    render();
    try {
      const res = await api('/api/campaigns/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          role_title: state.hmRole,
          city: state.hmCity,
          radius_km: 50,
          language: 'es',
          sample_limit: 5,
          use_ai: true,
        }),
      });
      if (res && res.campaign) {
        state.hmCampaign = res.campaign;
        showToast('Borradores listos para revisar');
      }
    } catch (e) {
      showToast('Error creando borradores: ' + e.message);
    } finally {
      state.hmPreviewLoading = false;
      render();
    }
  }

  async function copyTextClipboard(text, label) {
    const val = String(text || '').trim();
    if (!val) return;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(val);
        showToast((label || 'Copiado') + ': ' + val);
        return;
      }
    } catch (_) {}
    showToast(val);
  }

  async function loadYcCompanies(append = false) {
    if (append && state.ycLoadingMore) return;
    if (!append) {
      state.ycCompanies = [];
      state.ycOffset = 0;
      state.ycTotalFiltered = 0;
      state.ycLoading = true;
    } else {
      state.ycLoadingMore = true;
    }
    render();
    await bootReadyPromise;
    const params = new URLSearchParams();
    if (state.ycQuery.trim()) params.set('q', state.ycQuery.trim());
    if (state.ycBatch) params.set('batch', state.ycBatch);
    if (state.ycIndustry) params.set('industry', state.ycIndustry);
    if (state.ycEuRemote) params.set('eu_remote', '1');
    if (state.ycHiringOnly) params.set('hiring', '1');
    if (state.ycHasEmailOnly) params.set('has_email', '1');
    params.set('limit', '25');
    params.set('offset', String(state.ycOffset));
    try {
      const data = await api('/api/yc/companies?' + params.toString(), {}, 25000);
      const batch = Array.isArray(data && data.companies) ? data.companies : [];
      state.ycTotalFiltered = Number((data && data.total_filtered) || 0);
      state.ycStats = (data && data.stats) || state.ycStats;
      state.ycFacets = (data && data.facets) || state.ycFacets;
      state.ycOffset += batch.length;
      if (append) {
        const seen = new Set(state.ycCompanies.map(c => c.id || c.domain || c.name));
        const merged = state.ycCompanies.slice();
        for (const it of batch) {
          const k = it.id || it.domain || it.name;
          if (k && seen.has(k)) continue;
          if (k) seen.add(k);
          merged.push(it);
        }
        state.ycCompanies = merged;
      } else {
        state.ycCompanies = batch;
      }
    } catch (e) {
      showToast('Error cargando startups YC: ' + e.message);
    } finally {
      state.ycLoading = false;
      state.ycLoadingMore = false;
      render();
    }
  }

  async function syncYcDirectoryNow() {
    if (state.ycSyncing) return;
    state.ycSyncing = true;
    render();
    try {
      const res = await api('/api/yc/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ force: true }),
      }, 30000);
      if (res && res.ok) {
        showToast(`Directorio YC actualizado: ${res.total || 0} startups`);
        await loadYcCompanies(false);
      }
    } catch (e) {
      showToast('Error actualizando YC: ' + e.message);
    } finally {
      state.ycSyncing = false;
      render();
    }
  }

  async function discoverYcContact(comp) {
    if (!comp || !(comp.domain || comp.website)) return;
    state.ycDiscoveringDomain = comp.domain || comp.website;
    render();
    try {
      const res = await api('/api/contacts/discover', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          domain: comp.domain || '',
          website: comp.website || '',
          company: comp.name || '',
        }),
      }, 25000);
      if (res && res.contact) {
        comp.contact_intel = res.contact;
        const ems = res.contact.emails || [];
        if (ems.length) {
          showToast(`${comp.name}: encontrado ${ems[0].address}${res.contact.mx_verified ? ' (MX ok)' : ''}`);
        } else if (res.contact.ats_provider) {
          showToast(`${comp.name}: detectado ATS ${res.contact.ats_provider}`);
        } else {
          showToast(`${comp.name}: dominio verificado (sin buzón público directo)`);
        }
      }
    } catch (e) {
      showToast('No se pudo verificar: ' + e.message);
    } finally {
      state.ycDiscoveringDomain = '';
      render();
    }
  }

  async function addYcAtsPortal(comp) {
    const intel = (comp && comp.contact_intel) || {};
    if (!intel.ats_provider || !intel.ats_token) return;
    try {
      const res = await api('/api/yc/add-ats', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          company: comp.name,
          ats_provider: intel.ats_provider,
          ats_token: intel.ats_token,
          note: `YC ${comp.batch || ''} · ${comp.all_locations || ''}`.trim(),
        }),
      });
      if (res && res.ok) {
        showToast(res.added
          ? `${comp.name} añadido a portales ATS (${intel.ats_provider})`
          : `${comp.name} ya estaba en tus portales ATS`);
      }
    } catch (e) {
      showToast('Error añadiendo ATS: ' + e.message);
    }
  }

  async function addYcToOutreachCrm(comp, explicitEmail) {
    if (!comp) return;
    const intel = comp.contact_intel || {};
    const firstEm = (intel.emails && intel.emails[0]) || null;
    const chosenEmail = explicitEmail || (firstEm && firstEm.address) || '';
    const chosenObj = (intel.emails || []).find(e => e.address === chosenEmail) || firstEm;
    try {
      const res = await api('/api/campaigns/add-company', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          slug: state.crmSelectedSlug || 'yc_outreach',
          company_id: comp.id,
          company: comp.name,
          domain: comp.domain || '',
          batch: comp.batch || '',
          city: comp.all_locations || (comp.is_remote ? 'Remoto' : ''),
          sector: comp.industry || 'Tech',
          one_liner: comp.one_liner || '',
          web: comp.website || '',
          to_email: chosenEmail,
          contact_role: (chosenObj && chosenObj.role_type) || '',
          source_url: (chosenObj && chosenObj.source_url) || '',
          mx_verified: Boolean(intel.mx_verified),
          careers_url: intel.careers_url || comp.website || '',
          x_handle: intel.x_handle || '',
          role_title: state.hmRole || 'Software / AI Engineer',
          language: 'es',
        }),
      });
      if (res && res.campaign) {
        state.crmSelectedSlug = res.campaign.slug;
        state.crmActiveCampaign = res.campaign;
        showToast(`${comp.name} guardado en Mi tablero CRM`);
      }
    } catch (e) {
      showToast('Error añadiendo al CRM: ' + e.message);
    }
  }

  async function loadCrmCampaigns(preferredSlug) {
    state.crmLoading = true;
    render();
    try {
      const res = await api('/api/campaigns');
      const list = Array.isArray(res && res.campaigns) ? res.campaigns : [];
      state.crmCampaigns = list;
      const slug = preferredSlug || state.crmSelectedSlug || (list[0] && list[0].slug) || '';
      state.crmSelectedSlug = slug;
      if (slug) {
        const det = await api('/api/campaigns/' + encodeURIComponent(slug));
        state.crmActiveCampaign = (det && det.campaign) || null;
      } else {
        state.crmActiveCampaign = null;
      }
    } catch (e) {
      showToast('Error cargando tablero CRM: ' + e.message);
    } finally {
      state.crmLoading = false;
      render();
    }
  }

  async function updateCrmItemStatus(slug, companyId, status) {
    if (!slug || !companyId || !status) return;
    try {
      const res = await api('/api/campaigns/' + encodeURIComponent(slug) + '/item-status', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ company_id: companyId, status: status }),
      });
      if (res && res.campaign) {
        state.crmActiveCampaign = res.campaign;
        showToast('Estado actualizado a ' + status);
        render();
      }
    } catch (e) {
      showToast('Error actualizando estado: ' + e.message);
    }
  }

  // --- Ajustes Drawer ---
  async function openSettingsDrawer() {
    state.drawerOpen = true;
    renderDrawer();
    try {
      const [tr, ai, sy, db, doc, sum, stg, trd] = await Promise.all([
        api('/api/tracker').catch(() => ({ rows: [] })),
        api('/api/ai/status').catch(() => null),
        api('/api/portals/sync-status').catch(() => null),
        api('/api/preferences/dealbreakers').catch(() => null),
        api('/api/portals/doctor').catch(() => null),
        api('/api/pipeline/summary').catch(() => null),
        api('/api/settings').catch(() => ({})),
        api('/api/market/trends').catch(() => null),
      ]);
      state.trackerRows = (tr && tr.rows) || [];
      state.aiStatus = ai;
      state.syncStatus = sy;
      if (db && db.dealbreakers) state.dealbreakers = db.dealbreakers;
      if (doc && doc.ok) state.portalDoctor = doc;
      if (sum && sum.ok) {
        state.pipelineSummary = sum;
        if (typeof sum.new_offers_3d === 'number') state.newOffersCount3d = sum.new_offers_3d;
      }
      if (stg && typeof stg === 'object') state.drawerSettings = stg;
      if (trd && trd.ok) state.marketTrends = trd;
      renderDrawer();
    } catch (_) {}
  }

  function closeSettingsDrawer() {
    state.drawerOpen = false;
    const ov = document.getElementById('settingsOverlay');
    if (ov) ov.classList.remove('open');
  }

  async function saveAiKeyFromDrawer() {
    const keyInp = document.getElementById('drawerAiKeyInput');
    const provSel = document.getElementById('drawerAiProvider');
    const keyVal = keyInp ? keyInp.value.trim() : '';
    const prov = provSel ? provSel.value : 'nvidia_nim';
    try {
      await api('/api/ai/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(Object.assign({ cloud_provider: prov }, keyVal ? { api_key: keyVal } : {})),
      });
      const test = await api('/api/ai/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cloud_provider: prov }),
      });
      state.aiStatus = await api('/api/ai/status').catch(() => state.aiStatus);
      showToast(test && test.ok ? 'IA conectada correctamente' : ('Aviso IA: ' + (test.error || 'revisa tu clave')));
      renderDrawer();
    } catch (e) {
      showToast('Error IA: ' + e.message);
    }
  }

  async function triggerPortalSyncNow() {
    try {
      await api('/api/portals/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ wait: false }),
      });
      showToast('Actualizando ofertas en segundo plano...');
      state.syncStatus = await api('/api/portals/sync-status').catch(() => state.syncStatus);
      renderDrawer();
    } catch (e) {
      showToast('Error al sincronizar: ' + e.message);
    }
  }

  async function saveServerConnection(customUrl) {
    const inp = document.getElementById('drawerServerUrl');
    const tokInp = document.getElementById('drawerApiToken');
    const raw = customUrl != null ? customUrl : (inp ? inp.value.trim() : '');
    if (tokInp) {
      const tok = tokInp.value.trim();
      if (tok) localStorage.setItem('autojob_api_token', tok);
      else localStorage.removeItem('autojob_api_token');
    }
    try {
      const normalized = (window.MobileConfig && window.MobileConfig.normalizeServerUrl)
        ? window.MobileConfig.normalizeServerUrl(raw)
        : raw.replace(/\/+$/, '');
      if (normalized) localStorage.setItem('autojob_server_url', normalized);
      else localStorage.removeItem('autojob_server_url');
      await bootstrap();
      showToast(state.healthOk ? 'Conectado al servidor' : 'No responde el servidor');
      renderDrawer();
    } catch (e) {
      showToast(e.message);
    }
  }

  // --- Renderizado principal ---
  function render() {
    const meta = SLIDE_META[state.slide] || SLIDE_META[1];
    document.getElementById('stepTitle').textContent = meta.title;
    document.getElementById('stepCount').textContent = `Paso ${meta.step} de ${meta.total}`;
    document.getElementById('progressFill').style.width = `${Math.round((meta.step / meta.total) * 100)}%`;

    const backBtn = document.getElementById('backBtn');
    backBtn.disabled = state.slide <= 1;

    const stage = document.getElementById('slideStage');
    const footer = document.getElementById('slideFooterInner');
    const isWide = state.slide === 3 && state.browseMode === 'map';

    if (state.booting && !state.hasProfile) {
      stage.innerHTML = `
        <div class="slide-inner">
          <div class="glass-card" style="text-align:center; padding: 36px 20px;">
            ${I.thinkingOrb('searching', 84)}
            <h1 class="slide-h1" style="margin-top:16px;">Conectando con AutoJob...</h1>
            <p class="slide-lead">Comprobando el servidor y tu perfil.</p>
          </div>
        </div>`;
      footer.innerHTML = `<button class="btn-soft" style="width:100%" disabled>Iniciando...</button>`;
      return;
    }

    if (state.serverPromptNeeded) {
      stage.innerHTML = renderServerNeededSlide();
      footer.innerHTML = `<button class="btn-primary" id="btnConnectUsb">${I.svg('wifi', '', 19)} Probar conexión USB (127.0.0.1:8931)</button>`;
      document.getElementById('btnConnectUsb').onclick = () => saveServerConnection('http://127.0.0.1:8931');
      const saveBtn = document.getElementById('btnSaveFirstUrl');
      if (saveBtn) {
        saveBtn.onclick = () => {
          const v = document.getElementById('firstServerUrl').value.trim();
          saveServerConnection(v);
        };
      }
      return;
    }

    let bodyHtml = '';
    let footerHtml = '';

    if (state.slide === 1) {
      ({ bodyHtml, footerHtml } = buildSlide1());
    } else if (state.slide === 2) {
      ({ bodyHtml, footerHtml } = buildSlide2());
    } else if (state.slide === 3) {
      ({ bodyHtml, footerHtml } = buildSlide3());
    } else if (state.slide === 4) {
      ({ bodyHtml, footerHtml } = buildSlide4());
    } else if (state.slide === 5) {
      ({ bodyHtml, footerHtml } = buildSlide5());
    } else if (state.slide === 6) {
      ({ bodyHtml, footerHtml } = buildSlide6());
    } else if (state.slide === 7) {
      ({ bodyHtml, footerHtml } = buildSlide7());
    } else if (state.slide === 8) {
      ({ bodyHtml, footerHtml } = buildSlide8HiddenMarket());
    }

    stage.innerHTML = `<div class="slide-inner${isWide ? ' slide-inner--wide' : ''}">${bodyHtml}</div>`;
    footer.innerHTML = footerHtml;
    wireSlideEvents();

    if (state.slide === 3 && state.browseMode === 'map') {
      renderSlide3MapRegion();
    }
    renderBottomSheet();
  }

  function renderServerNeededSlide() {
    return `
      <div class="slide-inner">
        <div class="glass-card" style="text-align:center; padding: 26px 20px;">
          <div class="easont-icon-box" style="margin: 0 auto 14px; width: 64px; height: 64px;">${I.svg('wifi', '', 30)}</div>
          <h1 class="slide-h1">Conecta con tu ordenador</h1>
          <p class="slide-lead">Si estás con cable USB en pruebas, pulsa el botón de abajo. Si usas Tailscale fuera de casa, pega la dirección HTTPS:</p>
          <input id="firstServerUrl" type="url" class="field-input" style="margin-top:14px;" placeholder="https://tu-pc.tailnet.ts.net" />
          <button id="btnSaveFirstUrl" class="btn-soft" style="width:100%; margin-top:10px;">Guardar dirección</button>
        </div>
      </div>`;
  }

  // --- SLIDE 1: TU PERFIL ---
  function buildSlide1() {
    if (state.uploadingCv) {
      return {
        bodyHtml: `
          <div class="glass-card" style="text-align:center; padding: 36px 20px;">
            ${I.thinkingOrb('searching', 88)}
            <h1 class="slide-h1" style="margin-top:16px;">Leyendo tu currículum...</h1>
            <p class="slide-lead">Detectando tu experiencia, formación e idiomas.</p>
          </div>`,
        footerHtml: `<button class="btn-soft" style="width:100%" disabled>Procesando PDF...</button>`,
      };
    }

    if (state.hasProfile) {
      const name = (state.masterResume.contact && state.masterResume.contact.name) || state.profile.name || 'Candidato';
      const skills = ((state.masterResume.skills && state.masterResume.skills.core) || []).slice(0, 6);
      const st0 = (state.stories && state.stories[0]) || {};
      return {
        bodyHtml: `
          <div class="glass-card">
            <span class="pill-badge pill-badge--ok">${I.svg('check', '', 15)} Perfil listo</span>
            <h1 class="slide-h1" style="margin-top:12px;">Hola, ${esc(name)}</h1>
            <p class="slide-lead">Ya tengo tu currículum base guardado. Puedes empezar directamente a buscar empleo o subir un PDF nuevo.</p>
            ${skills.length ? `<div class="chip-row" style="margin-top:14px;">${skills.map(s => `<span class="chip chip--ok">${esc(s)}</span>`).join('')}</div>` : ''}
            <div style="display:flex; flex-wrap:wrap; gap:8px; margin-top:16px;">
              <button id="btnTriggerCvInput" class="btn-soft">${I.svg('upload', '', 18)} Subir otro PDF</button>
              <button id="btnToggleStories" class="btn-soft">${I.svg('sparkles', '', 18)} ${state.stories.length ? 'Editar logro real' : 'Añadir un logro real'}</button>
            </div>
          </div>
          ${state.storiesOpen ? `
            <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
              <div style="font-weight:800;">Un logro real que quieras destacar</div>
              <div class="slide-caption">Se usará al adaptar tu CV y preparar mensajes cortos (cero inventos):</div>
              <input id="storyTitleInput" type="text" class="field-input" value="${esc(st0.title || '')}" placeholder="Proyecto o problema resuelto..." />
              <textarea id="storyActionInput" rows="2" class="field-input" style="min-height:72px;" placeholder="Qué hiciste exactamente...">${esc(st0.action || '')}</textarea>
              <input id="storyMetricInput" type="text" class="field-input" value="${esc(st0.metric || '')}" placeholder="Resultado medible (ej. de 14 s a 90 ms)" />
              <button id="btnSaveStory" class="btn-primary" style="min-height:46px;" ${state.storiesSaving ? 'disabled' : ''}>Guardar logro</button>
            </div>` : ''}`,
        footerHtml: `<button id="btnSlide1Next" class="btn-primary">Empezar a buscar empleo ${I.svg('arrowRight', '', 19)}</button>`,
      };
    }

    return {
      bodyHtml: `
        <div class="glass-card" style="text-align:center; padding: 28px 20px;">
          <div class="easont-icon-box" style="margin: 0 auto 14px; width: 64px; height: 64px;">${I.svg('fileText', '', 30)}</div>
          <h1 class="slide-h1">Sube tu currículum</h1>
          <p class="slide-lead">Elige tu PDF actual. No tendrás que rellenar formularios largos: leo tu experiencia automáticamente.</p>
        </div>
        <div class="glass-card step-item">
          <div class="easont-icon-box easont-icon-box--ok" style="width:44px;height:44px;">${I.svg('shieldCheck', '', 22)}</div>
          <div>
            <div style="font-weight:800;font-size:15px;">Siempre bajo tu control</div>
            <div class="slide-caption">Nunca inventamos datos ni enviamos ninguna candidatura sin tu confirmación.</div>
          </div>
        </div>`,
      footerHtml: `<button id="btnTriggerCvInput" class="btn-primary">${I.svg('upload', '', 19)} Subir mi CV en PDF</button>`,
    };
  }

  // --- SLIDE 2: PORTADA 3 CAMINOS ---
  function buildSlide2() {
    return {
      bodyHtml: `
        <div>
          <h1 class="slide-h1">¿Cómo buscamos hoy?</h1>
          <p class="slide-lead">Elige una opción y la aplicación te lleva paso a paso.</p>
        </div>

        <button id="cardGoMap" class="choice-card">
          <div class="easont-icon-box">${I.svg('mapPin', '', 26)}</div>
          <div style="flex:1; min-width:0;">
            <div style="font-size:18px; font-weight:800;">Explorar en el mapa</div>
            <div class="slide-caption">Mira ofertas cerca de tu ciudad o en remoto tocando cada burbuja.</div>
          </div>
          <span style="color:var(--accent);">${I.svg('chevronRight', '', 22)}</span>
        </button>

        <button id="cardGoList" class="choice-card">
          <div class="easont-icon-box easont-icon-box--ok">${I.svg('sparkles', '', 26)}</div>
          <div style="flex:1; min-width:0;">
            <div style="font-size:18px; font-weight:800;">Mejores ofertas para mí</div>
            <div class="slide-caption">Revisa tarjetas grandes una por una ordenadas según tu perfil.</div>
          </div>
          <span style="color:var(--accent);">${I.svg('chevronRight', '', 22)}</span>
        </button>

        <button id="cardGoNewOffers" class="choice-card">
          <div class="easont-icon-box" style="background:rgba(16,185,129,0.16); color:var(--ok);">${I.svg('refresh', '', 26)}</div>
          <div style="flex:1; min-width:0;">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <span style="font-size:18px; font-weight:800;">Nuevas ofertas (3 días)</span>
              ${state.newOffersCount3d > 0 ? `<span class="pill-badge pill-badge--ok">${state.newOffersCount3d} nuevas</span>` : ''}
            </div>
            <div class="slide-caption">Vacantes recién añadidas; se mantienen en este apartado durante 3 días.</div>
          </div>
          <span style="color:var(--accent);">${I.svg('chevronRight', '', 22)}</span>
        </button>

        <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
          <div style="display:flex; align-items:center; gap:12px;">
            <div class="easont-icon-box" style="width:44px; height:44px;">${I.svg('link', '', 22)}</div>
            <div>
              <div style="font-size:17px; font-weight:800;">Ya tengo un enlace</div>
              <div class="slide-caption">Pega una oferta de LinkedIn u otro portal</div>
            </div>
          </div>
          <div style="display:flex; gap:8px;">
            <input id="linkedinUrlInput" type="url" class="field-input" placeholder="https://www.linkedin.com/jobs/view/..." />
            <button id="btnInspectUrl" class="btn-primary" style="width:auto; min-width:74px; min-height:48px;">Ir</button>
          </div>
        </div>

        <div class="glass-card" style="display:flex; flex-direction:column; gap:8px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <div>
              <div style="font-size:16px; font-weight:800;">Calculadora de Mercado</div>
              <div class="slide-caption" style="font-size:12.5px;">Comprueba qué porcentaje del catálogo encaja con tus filtros mínimos.</div>
            </div>
            <button id="btnCalcMarket" type="button" class="btn-soft" style="min-height:36px; padding:4px 12px; font-size:13px;">Calcular</button>
          </div>
          <div class="chip-row">
            <button type="button" id="chipCalcRemote" class="chip ${state.marketCalcRemote ? 'chip--active' : ''}">Remoto</button>
            <button type="button" id="chipCalcSpain" class="chip ${state.marketCalcSpain ? 'chip--active' : ''}">España</button>
            <button type="button" id="chipCalcSal45" class="chip ${state.marketCalcMinSal >= 45000 ? 'chip--active' : ''}">&ge; 45k &euro;</button>
          </div>
          ${state.marketReality ? `
            <div style="font-size:13.5px; font-weight:700; color:var(--accent);">
              El ${state.marketReality.market_pct}% del mercado (${Number(state.marketReality.matching_count || 0).toLocaleString('es-ES')} de ${Number(state.marketReality.total_catalog || 0).toLocaleString('es-ES')} ofertas) cumple tus criterios.
            </div>` : ''}
        </div>

        <button id="btnGoHiddenMarket" class="btn-link-subtle">
          ${I.svg('mail', '', 18)} Escribir a empresas que no han publicado oferta
        </button>`,
      footerHtml: `<button id="btnFooterMap" class="btn-primary">${I.svg('compass', '', 19)} Abrir el mapa de ofertas</button>`,
    };
  }

  // --- SLIDE 3: MAPA REAL O LISTA 1-A-1 ---
  function buildSlide3() {
    const modeBtnLabel = state.browseMode === 'map'
      ? `${I.svg('list', '', 17)} Ver en lista`
      : `${I.svg('mapPin', '', 17)} Ver en mapa`;

    const hasSpeech = Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
    const controlsHtml = `
      <div style="display:flex; gap:8px;">
        <div style="flex:1; position:relative;">
          <input id="offerSearchInput" type="search" class="field-input" style="padding-left:40px;${hasSpeech ? ' padding-right:42px;' : ''}"
            placeholder="Puesto, ciudad o ej. 'python remoto españa'..." value="${esc(state.searchQuery)}" />
          <span style="position:absolute; left:12px; top:50%; transform:translateY(-50%); color:var(--text-muted); pointer-events:none;">
            ${I.svg('search', '', 18)}
          </span>
          ${hasSpeech ? `
            <button id="btnVoiceSearch" type="button" title="Buscar por voz"
              style="position:absolute; right:6px; top:50%; transform:translateY(-50%); background:none; border:none; color:var(--accent); cursor:pointer; padding:6px; display:flex;">
              ${I.svg('mic', '', 18)}
            </button>` : ''}
        </div>
        <button id="btnToggleBrowseMode" class="btn-soft" style="flex-shrink:0;">${modeBtnLabel}</button>
      </div>
      <div class="chip-row">
        ${[
          { id: 'all', label: 'Todos' },
          { id: 'new24h', label: 'Últimas 24h' },
          { id: 'new3d', label: 'Nuevas (3d)' },
          { id: 'es', label: 'España' },
          { id: 'remote', label: 'Remoto' },
          { id: 'match', label: 'Match' },
          { id: 'needs_review', label: 'Revisar' },
          { id: 'mismatch', label: 'Descartar' },
          { id: 'direct_role', label: 'DirectRoles' },
          { id: 'freelance_gig', label: 'Freelance' },
        ].map(f => `
          <button class="chip ${isFilterChipActive(f.id) ? 'chip--active' : ''}" data-filter="${f.id}" aria-pressed="${isFilterChipActive(f.id) ? 'true' : 'false'}">${f.label}</button>
        `).join('')}
        <button id="btnToggleNoise" class="chip ${state.hideNoise ? 'chip--active' : ''}" aria-pressed="${state.hideNoise ? 'true' : 'false'}">
          ${I.svg('shieldCheck', '', 15)} Sin intermediarios
        </button>
        ${(state.searchQuery.trim() || state.filterSpain || state.filterRemote || state.filterNewOnly || state.hideNoise)
          ? `<button id="btnSaveSearchPreset" class="chip" style="border-color:var(--accent-soft); color:var(--accent); font-weight:700;">+ Guardar búsqueda</button>`
          : ''}
        ${state.dismissedKeys.size
          ? `<button id="btnRestoreDismissedChip" class="chip">${I.svg('refresh', '', 13)} Restaurar (${state.dismissedKeys.size})</button>`
          : ''}
      </div>
      ${state.savedSearches.length ? `
        <div class="chip-row" style="margin-top:-2px;">
          ${state.savedSearches.slice(0, 6).map(s => `
            <span class="chip" style="padding-right:6px; gap:6px;">
              <button type="button" data-preset-id="${esc(s.id)}" style="background:none; border:none; padding:0; color:inherit; font:inherit; cursor:pointer;">${esc(s.name)}</button>
              <button type="button" data-del-preset-id="${esc(s.id)}" aria-label="Borrar búsqueda" style="background:none; border:none; padding:0 2px; color:var(--text-muted); cursor:pointer; display:inline-flex;">${I.svg('x', '', 12)}</button>
            </span>`).join('')}
        </div>` : ''}`;

    if (state.browseMode === 'map') {
      return {
        bodyHtml: `
          ${controlsHtml}
          <div class="map-shell" data-no-swipe="1">
            <div id="offersMapBox" class="offers-map-box"></div>
            <button id="btnFloatingRemote" class="map-floating-remote">
              ${I.svg('globe', '', 16)}
              <span id="floatingRemoteCount">Remoto · ${state.remoteCount}</span>
            </button>
            <div class="map-status-note">
              <span id="mapStatusPill" class="map-status-pill">${esc(state.mapStatusText || 'Toca una burbuja para ver ofertas')}</span>
              <button id="btnRetryMapPill" type="button" class="map-status-pill" style="display:${state.mapError ? 'inline-flex' : 'none'}; margin-left:6px; pointer-events:auto; cursor:pointer; background:var(--accent); color:#fff; border-color:transparent;">Reintentar</button>
            </div>
          </div>`,
        footerHtml: `<button id="btnOpenTopZone" class="btn-primary">${I.svg('briefcase', '', 19)} Ver mejores ofertas disponibles</button>`,
      };
    }

    // Lista múltiple con swipe lateral (derecha = favoritos, izquierda = descartar)
    if (state.mapLoading) {
      return {
        bodyHtml: `${controlsHtml}
          <div class="glass-card" style="text-align:center; padding:32px;">
            ${I.thinkingOrb('searching', 76)}
            <p class="slide-lead" style="margin-top:12px;">Buscando las mejores ofertas para ti...</p>
          </div>`,
        footerHtml: `<button class="btn-soft" style="width:100%" disabled>Cargando...</button>`,
      };
    }

    if (!state.listOffers.length) {
      return {
        bodyHtml: `${controlsHtml}
          <div class="glass-card" style="text-align:center; padding:26px;">
            <h2 class="slide-h2">Sin resultados con ese filtro</h2>
            <p class="slide-lead">Prueba otra palabra o pulsa en "Todos".</p>
          </div>`,
        footerHtml: `<button id="btnClearListFilter" class="btn-primary">Ver todas las ofertas</button>`,
      };
    }

    const visible = getVisibleListOffers();
    const hasMoreServer = state.listOffset < state.listTotalFiltered;
    if (!visible.length) {
      return {
        bodyHtml: `${controlsHtml}
          <div class="glass-card" style="text-align:center; padding:26px; display:flex; flex-direction:column; gap:12px; align-items:center;">
            <h2 class="slide-h2">${hasMoreServer ? 'Estas ofertas ya están guardadas o descartadas' : 'Ya revisaste todas las ofertas de esta vista'}</h2>
            <p class="slide-lead" style="margin:0;">Tienes ${state.favorites.length} guardadas en favoritos y ${state.dismissedKeys.size} descartadas.</p>
            ${hasMoreServer ? `<button id="btnLoadMoreListEmpty" class="btn-primary" style="width:auto; min-height:44px; font-size:14px;" ${state.listLoadingMore ? 'disabled' : ''}>${state.listLoadingMore ? 'Cargando más...' : 'Cargar más ofertas'}</button>` : ''}
            ${state.dismissedKeys.size ? `<button id="btnResetDismissed" class="btn-soft" style="width:auto; min-height:44px; font-size:14px;">Recuperar descartadas</button>` : ''}
          </div>`,
        footerHtml: `<button id="btnSwitchToMapFooter" class="btn-soft" style="width:100%;">${I.svg('mapPin', '', 18)} Explorar en el mapa</button>`,
      };
    }

    const slice = visible.slice(0, state.listVisibleCount);
    const totalRemaining = Math.max(0, (visible.length - slice.length) + Math.max(0, state.listTotalFiltered - state.listOffset));
    const listHeaderTotal = (state.listTotalFiltered || visible.length).toLocaleString('es-ES');
    const listHeaderExtra = state.listTotalFiltered > visible.length ? ` (${visible.length} cargadas)` : '';
    const cardsHtml = slice.map((o, idx) => {
      const mPct = Math.round(Number(o.unified_match_pct || o.rank_score || o.keyword_coverage_pct || 72));
      const sSal = formatSalary(o.salary);
      const preview = String(o.description || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
      return `
        <div class="swipe-card-wrap" data-swipe-wrap="${idx}">
          <div class="swipe-card-bg" data-swipe-bg="${idx}" aria-hidden="true">
            <span class="swipe-card-bg-side">${I.svg('heartFilled', '', 18)} Favorito</span>
            <span class="swipe-card-bg-side">Descartar ${I.svg('x', '', 18)}</span>
          </div>
          <div class="glass-card swipe-card-fg" data-list-card="${idx}" style="padding:15px; display:flex; flex-direction:column; gap:10px;">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
              <div style="min-width:0; flex:1;">
                <h2 class="slide-h2" style="font-size:18px; line-height:1.25;">${esc(o.title || 'Oferta')}</h2>
                <div style="font-size:14px; font-weight:700; color:var(--accent); margin-top:2px;">
                  ${esc(o.company || 'Empresa')}
                </div>
              </div>
              <span class="pill-badge pill-badge--ok" style="flex-shrink:0;">${mPct}%</span>
            </div>
            <div class="chip-row">
              ${o.is_new_24h ? `<span class="pill-badge pill-badge--ok">Últimas 24h</span>` : (o.is_new_3d ? `<span class="pill-badge pill-badge--ok">Nueva · ${Number(o.new_days_left || 3)}d</span>` : '')}
              ${(o.age_days != null && Number(o.age_days) > 21) ? `<span class="pill-badge pill-badge--warn">&gt;21d (antigua)</span>` : ''}
              ${o.deadline ? `<span class="chip">Plazo: ${esc(o.deadline)}</span>` : ''}
              <span class="chip">${I.svg('mapPin', '', 14)} ${esc(o.hiring_jurisdiction || o.location || 'Remoto / España')}</span>
              ${sSal ? `<span class="chip chip--ok">${esc(sSal)}</span>` : ''}
              ${o.is_direct_ats ? `<span class="chip chip--ok">${I.svg('shieldCheck', '', 14)} Web directa</span>` : ''}
              ${o.opportunity_type === 'freelance_gig' ? `<span class="pill-badge pill-badge--accent">Freelance${(o.budget && (o.budget.min || o.budget.max)) ? ` · ${esc(String(o.budget.min || o.budget.max))}-${esc(String(o.budget.max || o.budget.min))} ${esc(o.budget.currency || 'USD')}` : ''}</span>` : ''}
              ${o.ghost_reason ? `<span class="pill-badge pill-badge--warn">${esc(o.ghost_reason)}</span>` : ''}
              ${(o.scam_signals && o.scam_signals.length) ? `<span class="pill-badge pill-badge--warn" style="border-color:var(--err); color:var(--err);">${esc(o.scam_signals[0])}</span>` : ''}
              ${(o.dealbreaker_violations && o.dealbreaker_violations.length) ? `<span class="pill-badge pill-badge--warn">${esc(o.dealbreaker_violations[0])}</span>` : ''}
            </div>
            ${preview ? `<p class="slide-caption" style="margin:0; font-size:13.5px; line-height:1.45;">${esc(preview.length > 150 ? preview.slice(0, 149) + '…' : preview)}</p>` : ''}
            <div style="display:flex; gap:8px; margin-top:2px;">
              <button type="button" class="btn-soft" data-swipe-left-idx="${idx}" style="min-height:38px; padding:6px 10px; font-size:13px;" title="Descartar">${I.svg('x', '', 15)} Descartar</button>
              <button type="button" class="btn-soft" data-inspect-idx="${idx}" style="flex:1; min-height:38px; padding:6px 10px; font-size:13px;">Ver detalles</button>
              <button type="button" class="btn-soft" data-swipe-right-idx="${idx}" style="min-height:38px; padding:6px 10px; font-size:13px; color:var(--accent); border-color:var(--accent-soft);" title="Guardar en favoritos">${I.svg('heart', '', 15)}</button>
            </div>
          </div>
        </div>`;
    }).join('');

    return {
      bodyHtml: `${controlsHtml}
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
          <span class="slide-caption" style="font-weight:700;">${listHeaderTotal} ofertas encontradas${listHeaderExtra}</span>
          <span class="slide-caption" style="font-size:12px;">Desliza → Favorito · ← Descartar</span>
        </div>
        ${state.dismissedKeys.size ? `
          <div style="display:flex; justify-content:flex-end;">
            <button id="btnResetDismissed" type="button" class="btn-link-subtle" style="font-size:12.5px; padding:2px 6px;">Recuperar ${state.dismissedKeys.size} descartadas</button>
          </div>` : ''}
        <div class="offer-swipe-list" data-no-swipe="1">${cardsHtml}</div>`,
      footerHtml: totalRemaining > 0
        ? `<button id="btnShowMoreList" class="btn-primary" ${state.listLoadingMore ? 'disabled' : ''}>${state.listLoadingMore ? 'Cargando más ofertas...' : `Mostrar más ofertas (${totalRemaining.toLocaleString('es-ES')} restantes)`}</button>`
        : `<button id="btnSwitchToMapFooter" class="btn-soft" style="width:100%;">${I.svg('mapPin', '', 18)} Explorar en el mapa</button>`,
    };
  }

  // --- SLIDE 4: MATCH Y HABILIDADES ---
  function buildSlide4() {
    const off = state.selectedOffer || {};
    const det = (state.describeData && state.describeData.details) || {};
    const ks = (state.describeData && state.describeData.keyword_scan) || {};
    const matched = (ks.matched_skills && ks.matched_skills.length ? ks.matched_skills : off.matched_skills) || [];
    const gaps = (ks.gap_skills && ks.gap_skills.length ? ks.gap_skills : off.gap_skills) || [];
    const basePct = Number(
      off.unified_match_pct != null
        ? off.unified_match_pct
        : (off.rank_score != null ? off.rank_score : (ks.coverage_pct != null ? ks.coverage_pct : (off.keyword_coverage_pct || 74)))
    );
    const bonus = Math.min(20, state.confirmedSkills.size * 4);
    const pct = Math.min(99, Math.max(25, Math.round(basePct + bonus)));
    const favActive = isFavorite(off);
    const offerUrl = safeUrl(det.url || off.url);
    const locLabel = det.location || off.hiring_jurisdiction || off.location || (off.remote ? 'Remoto' : '');
    const salLabel = formatSalary(det.salary) || formatSalary(off.salary);
    const highlights = Array.isArray(det.highlights) ? det.highlights : [];
    const portalLabel = String(det.portal || off.portal || '').trim();
    const dateLabel = String(det.posted || off.date || off.first_seen || '').trim();
    const rawDesc = String(det.description_text || off.description || '').replace(/<[^>]+>/g, ' ').replace(/\n{3,}/g, '\n\n').trim();
    const isLongDesc = rawDesc.length > 420;
    const shownDesc = (isLongDesc && !state.descExpanded) ? rawDesc.slice(0, 420).trimEnd() + '…' : rawDesc;

    const r = 42;
    const circ = 2 * Math.PI * r;
    const dash = circ - (pct / 100) * circ;
    const fb = det.fit_breakdown || null;
    const ef = (state.describeData && state.describeData.eval_freshness) || null;
    const staleLabel = ef && ef.stale
      ? (ef.posting_updated ? 'Oferta actualizada' : 'Evaluado con perfil anterior')
      : '';
    const hasQueueNav = Array.isArray(state.inspectQueue) && state.inspectQueue.length > 1 && state.inspectIndex >= 0;

    return {
      bodyHtml: `
        ${hasQueueNav ? `
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
            <button id="btnInspectPrev" type="button" class="btn-soft" style="min-height:36px; padding:6px 12px; font-size:13px;" ${state.inspectIndex <= 0 ? 'disabled' : ''}>
              ${I.svg('arrowLeft', '', 15)} Anterior
            </button>
            <span class="slide-caption" style="font-size:12.5px; font-weight:700;">Oferta ${state.inspectIndex + 1} de ${state.inspectQueue.length}</span>
            <button id="btnInspectNext" type="button" class="btn-soft" style="min-height:36px; padding:6px 12px; font-size:13px;" ${state.inspectIndex >= state.inspectQueue.length - 1 ? 'disabled' : ''}>
              Siguiente ${I.svg('arrowRight', '', 15)}
            </button>
          </div>` : ''}
        <div class="glass-card" style="display:flex; flex-direction:column; gap:12px;">
          <div style="display:flex; align-items:center; gap:16px;">
            <svg width="102" height="102" viewBox="0 0 102 102" style="flex-shrink:0;">
              <circle cx="51" cy="51" r="${r}" fill="none" stroke="var(--glass-outline)" stroke-width="10"/>
              <circle cx="51" cy="51" r="${r}" fill="none" stroke="var(--accent)" stroke-width="10"
                stroke-linecap="round" stroke-dasharray="${circ}" stroke-dashoffset="${dash}"
                transform="rotate(-90 51 51)" style="transition: stroke-dashoffset 280ms ease;"/>
              <text x="51" y="57" text-anchor="middle" font-size="22" font-weight="800" fill="currentColor">${pct}%</text>
            </svg>
            <div style="min-width:0; flex:1;">
              <div class="slide-caption" style="font-weight:700;">${esc(off.company || 'Oferta seleccionada')}</div>
              <h1 class="slide-h2" style="margin-top:2px;">${esc(off.title || 'Puesto')}</h1>
              <div style="margin-top:6px; display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                <span class="pill-badge pill-badge--ok">${pct >= 75 ? 'Muy buen encaje' : 'Encaje mejorable'}</span>
                ${staleLabel ? `<span class="pill-badge pill-badge--warn">${esc(staleLabel)}</span>` : ''}
                ${staleLabel ? `<button id="btnRecalcFit" type="button" class="chip" style="min-height:32px; padding:4px 10px; border-color:var(--accent); color:var(--accent); font-weight:700;">${I.svg('refresh', '', 14)} Recalcular</button>` : ''}
                <button id="btnToggleFavSlide4" class="chip" style="min-height:32px; padding:4px 10px; ${favActive ? 'border-color:var(--accent);color:var(--accent);font-weight:700;' : ''}">
                  ${I.svg(favActive ? 'heartFilled' : 'heart', '', 15)} ${favActive ? 'Guardada' : 'Guardar'}
                </button>
              </div>
            </div>
          </div>
          ${fb ? `
            <div class="fit-bars-grid">
              ${[
                { label: 'Stack técnico', val: fb.stack },
                { label: 'Nivel', val: fb.seniority },
                { label: 'Modalidad', val: fb.logistics },
                { label: 'Curva', val: fb.growth },
              ].map(ax => `
                <div class="fit-bar-item">
                  <div class="fit-bar-head"><span>${ax.label}</span><span>${Math.round(Number(ax.val || 0))}%</span></div>
                  <div class="fit-bar-track"><div class="fit-bar-fill" style="width:${Math.max(8, Math.min(100, Number(ax.val || 0)))}%;"></div></div>
                </div>`).join('')}
            </div>` : ''}
        </div>

        ${state.describeLoading ? `<div class="slide-caption">Cargando detalles y requisitos de la oferta...</div>` : ''}
        ${(det.live_status && det.live_status.verdict === 'closed') ? `
          <div class="glass-card" style="border-color:var(--err); display:flex; align-items:center; justify-content:space-between; gap:10px; padding:12px 14px;">
            <div style="font-size:13.5px; color:var(--err); font-weight:700;">
              Esta vacante parece cerrada (${esc(det.live_status.reason || 'enlace inactivo')}).
            </div>
            <button id="btnDiscardClosedOffer" type="button" class="btn-soft" style="min-height:36px; font-size:12.5px; color:var(--err); border-color:var(--err); flex-shrink:0;">Descartar</button>
          </div>` : ''}

        <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
          <div style="font-size:13px; font-weight:800; color:var(--text-muted);">QUÉ OFRECE EL PUESTO</div>
          <div class="chip-row">
            ${locLabel ? `<span class="chip">${I.svg('mapPin', '', 14)} ${esc(locLabel)}</span>` : ''}
            ${(det.remote || off.remote) ? `<span class="chip chip--ok">${I.svg('globe', '', 14)} Remoto</span>` : ''}
            ${salLabel ? `<span class="chip chip--ok">${esc(salLabel)}</span>` : ''}
            ${portalLabel ? `<span class="chip">${esc(portalLabel)}</span>` : ''}
            ${dateLabel ? `<span class="chip">${esc(dateLabel.slice(0, 10))}</span>` : ''}
            ${off.is_recruiter ? `<span class="pill-badge pill-badge--warn">Intermediario</span>` : ''}
            ${off.ghost_reason ? `<span class="pill-badge pill-badge--warn">${esc(off.ghost_reason)}</span>` : ''}
            ${(off.scam_signals && off.scam_signals.length) ? `<span class="pill-badge pill-badge--warn" style="border-color:var(--err); color:var(--err);">${esc(off.scam_signals[0])}</span>` : ''}
          </div>
          ${highlights.length ? `
            <ul style="margin:0; padding-left:18px; display:flex; flex-direction:column; gap:4px; font-size:13.5px; color:var(--text-muted);">
              ${highlights.map(h => `<li>${esc(h)}</li>`).join('')}
            </ul>` : ''}
          ${shownDesc
            ? `<div style="font-size:14.5px; line-height:1.5; white-space:pre-line; color:var(--text);">${esc(shownDesc)}</div>`
            : `<div class="slide-caption">El portal de origen no incluyó descripción detallada en el feed. Puedes abrir el enlace original para verla completa.</div>`}
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            ${isLongDesc ? `<button id="btnToggleFullDesc" class="btn-soft" style="min-height:38px; font-size:13px; padding:6px 12px;">${state.descExpanded ? 'Mostrar menos' : 'Ver descripción completa'}</button>` : ''}
            ${offerUrl ? `<a href="${esc(offerUrl)}" target="_blank" rel="noopener" class="btn-soft" style="min-height:38px; font-size:13px; padding:6px 12px; text-decoration:none;">${I.svg('externalLink', '', 15)} Abrir oferta original</a>` : ''}
          </div>
        </div>

        <div class="glass-card">
          <div style="font-size:13px; font-weight:800; color:var(--text-muted); margin-bottom:10px;">LO QUE YA TIENES EN TU CV</div>
          <div class="chip-row">
            ${matched.length
              ? matched.slice(0, 10).map(s => `<span class="chip chip--ok">${I.svg('check', '', 15)} ${esc(s)}</span>`).join('')
              : `<span class="slide-caption">Tu experiencia general servirá como base.</span>`}
          </div>
        </div>

        <div class="glass-card">
          <div style="font-size:16px; font-weight:800;">¿También sabes algo de esto?</div>
          <div class="slide-caption" style="margin:4px 0 12px;">Toca solo lo que sea verdad. Nunca añadiremos habilidades que no hayas confirmado:</div>
          <div class="chip-row">
            ${gaps.length
              ? gaps.slice(0, 12).map(s => {
                  const active = state.confirmedSkills.has(s);
                  return `<button class="chip ${active ? 'chip--active' : ''}" data-gap="${esc(s)}">
                    ${active ? I.svg('check', '', 15) : ''} ${esc(s)}
                  </button>`;
                }).join('')
              : `<span class="slide-caption">No faltan requisitos técnicos clave para este puesto.</span>`}
          </div>
        </div>`,
      footerHtml: `<button id="btnBuildCv" class="btn-primary">${I.svg('sparkles', '', 19)} Crear mi CV para este puesto</button>`,
    };
  }

  // --- SLIDE 5: CV LISTO ---
  function buildSlide5() {
    if (state.tailorLoading) {
      const comp = (state.selectedOffer && state.selectedOffer.company) || 'esta oferta';
      return {
        bodyHtml: `
          <div class="glass-card" style="text-align:center; padding:40px 20px;">
            ${I.thinkingOrb('composing', 92)}
            <h1 class="slide-h1" style="margin-top:18px;">Adaptando tu currículum...</h1>
            <p class="slide-lead">Destacando tus logros reales para <strong>${esc(comp)}</strong> sin inventar nada.</p>
          </div>`,
        footerHtml: `<button class="btn-soft" style="width:100%;" disabled>Preparando tu PDF...</button>`,
      };
    }

    if (state.tailorError && !state.tailorResult) {
      return {
        bodyHtml: `
          <div class="glass-card">
            <span class="pill-badge pill-badge--warn">Aviso de IA</span>
            <h1 class="slide-h1" style="margin-top:10px;">No pude adaptar con IA</h1>
            <p class="slide-lead">${esc(state.tailorError)}</p>
            <div style="display:flex; flex-direction:column; gap:10px; margin-top:14px;">
              <button id="btnRetryTailor" class="btn-primary">${I.svg('refresh', '', 18)} Reintentar con IA</button>
              <button id="btnFallbackRender" class="btn-soft">${I.svg('fileText', '', 18)} Generar PDF directo con mi CV</button>
            </div>
          </div>`,
        footerHtml: `<button id="btnSkipToApply" class="btn-soft" style="width:100%;">Continuar igualmente ${I.svg('arrowRight', '', 18)}</button>`,
      };
    }

    const res = state.tailorResult || {};
    const rep = res.score_report || {};
    const score = rep.total_score != null ? Math.round(rep.total_score) : 88;
    const pdfPath = res.pdf_relpath || '';
    const pdfHref = pdfPath ? buildUrl('/api/document?path=' + encodeURIComponent(pdfPath)) : '';

    return {
      bodyHtml: `
        <div class="glass-card" style="display:flex; align-items:center; justify-content:space-between; gap:12px;">
          <div>
            <span class="pill-badge pill-badge--ok">${I.svg('check', '', 15)} Listo para enviar</span>
            <h1 class="slide-h1" style="margin-top:8px;">Nota de tu CV: ${score} / 100</h1>
            <p class="slide-caption" style="margin:4px 0 0;">Formato limpio y legible para filtros automáticos.</p>
          </div>
          <button id="btnUndoCv" class="btn-soft" style="min-height:40px; font-size:13px; flex-shrink:0;" title="Volver a la versión anterior">Deshacer</button>
        </div>

        <div class="glass-card">
          <div style="font-size:16px; font-weight:800; margin-bottom:10px;">Elige un diseño visual</div>
          <div class="grid-2">
            ${TEMPLATES.map(t => `
              <button class="template-card ${state.templateId === t.id ? 'template-card--active' : ''}" data-tpl="${t.id}">
                <div style="font-size:15px; font-weight:800;">${esc(t.label)}</div>
                <div class="slide-caption" style="font-size:12px; margin-top:2px;">${esc(t.note)}</div>
              </button>
            `).join('')}
          </div>
          <button id="btnToggleMaskContact" class="chip ${state.maskContact ? 'chip--active' : ''}" style="margin-top:12px;">
            ${I.svg('shieldCheck', '', 15)} ${state.maskContact ? 'Teléfono oculto en el PDF' : 'Ocultar teléfono en el PDF'}
          </button>
        </div>

        ${pdfHref ? `
          <a id="btnDownloadPdf" href="${esc(pdfHref)}" target="_blank" download class="btn-soft" style="width:100%; text-decoration:none;">
            ${I.svg('download', '', 19)} Descargar mi CV en PDF
          </a>` : `
          <button id="btnFallbackRender" class="btn-soft" style="width:100%;">
            ${I.svg('fileText', '', 19)} Compilar PDF ahora
          </button>`}`,
      footerHtml: `<button id="btnGoApply" class="btn-primary">Ir a enviar candidatura ${I.svg('arrowRight', '', 19)}</button>`,
    };
  }

  // --- SLIDE 6: ENVIAR CANDIDATURA ---
  function buildSlide6() {
    const off = state.selectedOffer || {};
    const url = safeUrl(off.url || '');
    const pdfPath = (state.tailorResult && state.tailorResult.pdf_relpath) || '';
    const pdfHref = pdfPath ? buildUrl('/api/document?path=' + encodeURIComponent(pdfPath)) : '';

    return {
      bodyHtml: `
        <div class="glass-card">
          <h1 class="slide-h1">Último paso: enviar</h1>
          <p class="slide-lead">Por seguridad, tú haces el envío final en la web de la empresa y yo lo dejo guardado.</p>
        </div>

        <div class="glass-card" style="display:flex; flex-direction:column; gap:14px;">
          <div class="step-item">
            <span class="step-num">1</span>
            <div>
              <div style="font-weight:800;">Abre la oferta de ${esc(off.company || 'la empresa')}</div>
              <div class="slide-caption">Sube el PDF que acabas de descargar.</div>
            </div>
          </div>
          <div class="step-item">
            <span class="step-num">2</span>
            <div>
              <div style="font-weight:800;">Vuelve aquí y confirma</div>
              <div class="slide-caption">La guardaremos en tu historial y preparamos la entrevista.</div>
            </div>
          </div>
        </div>

        ${url ? `
          <a id="btnOpenOfferUrl" href="${esc(url)}" target="_blank" rel="noopener" class="btn-soft" style="width:100%; text-decoration:none;">
            ${I.svg('externalLink', '', 19)} Abrir oferta para enviar
          </a>` : ''}
        <div class="glass-card" style="display:flex; flex-direction:column; gap:8px;">
          <div style="font-weight:800;">Mensaje corto (Prueba de trabajo)</div>
          <div class="slide-caption">Elige tono y copia este párrafo directo sin carta formal:</div>
          <div class="chip-row">
            ${[
              { id: 'professional', label: 'Profesional' },
              { id: 'friendly', label: 'Cercano' },
              { id: 'concise', label: 'Conciso' },
            ].map(t => `<button type="button" class="chip ${state.pitchTone === t.id ? 'chip--active' : ''}" data-pitch-tone="${t.id}">${t.label}</button>`).join('')}
          </div>
          ${state.pitchText ? `<div style="font-size:14px; line-height:1.45; padding:10px; border-radius:12px; background:var(--glass-surface-strong); border:1px solid var(--glass-outline);">${esc(state.pitchText)}</div>` : ''}
          <button id="btnGenCopyPitch" class="btn-soft" style="min-height:44px; font-size:14px;" ${state.pitchLoading ? 'disabled' : ''}>
            ${I.svg('mail', '', 17)} ${state.pitchText ? 'Copiar mensaje otra vez' : (off.opportunity_type === 'freelance_gig' ? 'Generar y copiar propuesta Freelance (1 toque)' : 'Generar y copiar mensaje corto')}
          </button>
        </div>

        <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <div>
              <div style="font-weight:800;">¿Quién está detrás de este puesto?</div>
              <div class="slide-caption" style="font-size:12.5px;">Contacta directo al responsable del equipo sin quedarte solo en el formulario ATS.</div>
            </div>
          </div>
          <button id="btnResolveDm" type="button" class="btn-soft" style="min-height:42px; font-size:13.5px;" ${state.dmLoading ? 'disabled' : ''}>
            ${I.svg('shieldCheck', '', 16)} ${state.dmLoading ? 'Analizando equipo y empresa...' : (state.dmData ? 'Actualizar responsable' : 'Identificar responsable del puesto')}
          </button>
          ${state.dmData ? (() => {
            const dm = state.dmData;
            const titles = Array.isArray(dm.target_titles) ? dm.target_titles : [];
            const people = Array.isArray(dm.extracted_people) ? dm.extracted_people : [];
            const directEmails = Array.isArray(dm.direct_emails) ? dm.direct_emails : [];
            const xray = dm.xray_links || {};
            const inboxes = Array.isArray(dm.public_inboxes) ? dm.public_inboxes : [];
            const hv = dm.hiring_velocity || null;
            const scopeLabel = dm.remote_scope === 'eu_compatible' ? 'Compatible EU/CET'
              : (dm.remote_scope === 'global' ? 'Remoto Global'
              : (dm.remote_scope === 'us_only' ? 'Solo US' : ''));
            const subj = encodeURIComponent(`Candidatura · ${off.title || 'Puesto'} en ${off.company || 'equipo'}`);
            const bodyQ = encodeURIComponent(state.pitchText || '');
            return `
              <div style="display:flex; flex-direction:column; gap:8px; padding-top:4px; border-top:1px solid var(--glass-outline);">
                <div class="chip-row">
                  <span class="pill-badge pill-badge--accent">Equipo: ${esc(dm.team || 'engineering')}</span>
                  ${dm.is_small_startup ? `<span class="pill-badge pill-badge--ok">Startup &lt;30 pers.</span>` : ''}
                  ${hv && hv.actively_hiring ? `<span class="pill-badge pill-badge--ok">Actively Hiring · ${hv.open_roles_count} vacantes</span>` : (hv && hv.open_roles_count >= 2 ? `<span class="chip">${hv.open_roles_count} vacantes</span>` : '')}
                  ${dm.equity_mentioned ? `<span class="pill-badge pill-badge--ok">Equity</span>` : ''}
                  ${scopeLabel ? `<span class="chip">${esc(scopeLabel)}</span>` : ''}
                  ${dm.mx_verified ? `<span class="pill-badge pill-badge--ok">MX OK (${esc(dm.domain || '')})</span>` : (dm.domain ? `<span class="chip">${esc(dm.domain)}</span>` : '')}
                </div>
                ${titles.length ? `<div class="slide-caption" style="font-size:12.5px;"><strong>Cargos objetivo:</strong> ${esc(titles.slice(0, 4).join(' · '))}</div>` : ''}
                ${directEmails.length ? `
                  <div style="display:flex; flex-direction:column; gap:5px; padding:8px 10px; border-radius:10px; background:var(--glass-surface-strong); border:1px solid var(--glass-outline);">
                    <div style="font-size:12px; font-weight:800; color:var(--accent);">EMAIL DIRECTO VERIFICADO EN OFERTA</div>
                    ${directEmails.slice(0, 2).map(em => `
                      <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; font-size:12.5px;">
                        <strong style="overflow:hidden; text-overflow:ellipsis;">${esc(em)}</strong>
                        <a href="mailto:${esc(em)}?subject=${subj}&body=${bodyQ}" class="btn-soft" style="min-height:30px; padding:3px 10px; font-size:11.5px; text-decoration:none; flex-shrink:0;">Enviar</a>
                      </div>`).join('')}
                    ${dm.apply_instruction ? `<div class="slide-caption" style="font-size:11.5px;">Nota: ${esc(dm.apply_instruction)}</div>` : ''}
                  </div>` : ''}
                ${people.length ? `
                  <div style="display:flex; flex-direction:column; gap:4px; padding:8px 10px; border-radius:10px; background:var(--glass-surface);">
                    <div style="font-size:12px; font-weight:800; color:var(--accent);">DETECTADOS EN LA OFERTA / WEB</div>
                    ${people.slice(0, 4).map(p => `
                      <div style="font-size:13px; display:flex; justify-content:space-between; gap:6px; align-items:center;">
                        <span><strong>${esc(p.name)}</strong> · ${esc(p.role || '')}${p.source === 'yc_waas' ? ' (YC)' : (p.source === 'hn_whoishiring' ? ' (HN)' : '')}</span>
                        ${p.linkedin_url ? `<a href="${esc(p.linkedin_url)}" target="_blank" rel="noopener" class="slide-caption" style="font-size:12px;">Perfil</a>` : ''}
                      </div>`).join('')}
                  </div>` : ''}
                ${inboxes.length ? `<div class="slide-caption" style="font-size:12.5px;"><strong>Buzón público:</strong> ${esc(inboxes[0].address)}</div>` : ''}
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                  ${xray.linkedin_people ? `<a href="${esc(xray.linkedin_people)}" target="_blank" rel="noopener" class="btn-soft" style="flex:1; min-height:38px; font-size:12.5px; text-decoration:none;">LinkedIn (equipo) ${I.svg('externalLink', '', 13)}</a>` : ''}
                  ${xray.google_xray ? `<a href="${esc(xray.google_xray)}" target="_blank" rel="noopener" class="btn-soft" style="flex:1; min-height:38px; font-size:12.5px; text-decoration:none;">Google X-Ray ${I.svg('externalLink', '', 13)}</a>` : ''}
                  ${xray.waas_company ? `<a href="${esc(xray.waas_company)}" target="_blank" rel="noopener" class="btn-soft" style="flex:1; min-height:38px; font-size:12.5px; text-decoration:none;">YC Founders ${I.svg('externalLink', '', 13)}</a>` : ''}
                  ${xray.wellfound_company ? `<a href="${esc(xray.wellfound_company)}" target="_blank" rel="noopener" class="btn-soft" style="flex:1; min-height:38px; font-size:12.5px; text-decoration:none;">Wellfound ${I.svg('externalLink', '', 13)}</a>` : ''}
                </div>
                <div style="display:flex; flex-direction:column; gap:6px; padding-top:6px; border-top:1px solid var(--glass-outline);">
                  <div style="font-size:12.5px; font-weight:700;">Generar email probable (si encontraste su nombre)</div>
                  <div style="display:flex; gap:6px;">
                    <input id="permFirstInput" type="text" class="field-input" style="flex:1; min-height:38px; font-size:13px;" value="${esc(state.permFirst)}" placeholder="Nombre" />
                    <input id="permLastInput" type="text" class="field-input" style="flex:1; min-height:38px; font-size:13px;" value="${esc(state.permLast)}" placeholder="Apellido" />
                  </div>
                  <div style="display:flex; gap:6px;">
                    <input id="permDomainInput" type="text" class="field-input" style="flex:1; min-height:38px; font-size:13px;" value="${esc(state.permDomain)}" placeholder="dominio.com" />
                    <button id="btnPermutateEmail" type="button" class="btn-soft" style="min-height:38px; padding:6px 12px; font-size:13px;" ${state.permLoading ? 'disabled' : ''}>
                      ${state.permLoading ? '...' : 'Calcular'}
                    </button>
                  </div>
                  ${state.permResults.length ? state.permResults.slice(0, 3).map((cand, cidx) => `
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; padding:6px 8px; border-radius:8px; background:var(--glass-surface); font-size:12.5px;">
                      <span style="min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
                        <strong>${esc(cand.email)}</strong> (${cand.weight_pct}%)${cand.mx_verified ? ' · MX OK' : ''}
                      </span>
                      <span style="display:flex; gap:4px; flex-shrink:0;">
                        <button type="button" class="btn-soft" style="min-height:30px; padding:3px 8px; font-size:11.5px;" data-perm-copy="${cidx}">Copiar</button>
                        <a href="mailto:${esc(cand.email)}?subject=${subj}&body=${bodyQ}" class="btn-soft" style="min-height:30px; padding:3px 8px; font-size:11.5px; text-decoration:none;">Enviar</a>
                      </span>
                    </div>`).join('') : ''}
                </div>
                <button id="btnLoadFollowups" type="button" class="btn-soft" style="min-height:38px; font-size:13px;" ${state.followupsLoading ? 'disabled' : ''}>
                  ${I.svg('mail', '', 14)} ${state.followupsLoading ? 'Preparando...' : 'Ver seguimientos (+3d / +5d / +7d)'}
                </button>
                ${(state.followupsOpen && state.followupsList.length) ? `
                  <div style="display:flex; flex-direction:column; gap:6px;">
                    ${state.followupsList.map((fu, fidx) => `
                      <div style="padding:8px 10px; border-radius:10px; background:var(--glass-surface); display:flex; flex-direction:column; gap:4px;">
                        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
                          <strong style="font-size:12.5px;">${esc(fu.label)}</strong>
                          <span style="display:flex; gap:4px;">
                            <button type="button" class="btn-soft" style="min-height:28px; padding:2px 8px; font-size:11.5px;" data-fu-copy="${fidx}">Copiar</button>
                            ${fu.mailto_url ? `<a href="${esc(fu.mailto_url)}" class="btn-soft" style="min-height:28px; padding:2px 8px; font-size:11.5px; text-decoration:none;">Correo</a>` : ''}
                          </span>
                        </div>
                        <div class="slide-caption" style="font-size:12px; white-space:pre-line;">${esc(fu.body)}</div>
                      </div>`).join('')}
                  </div>` : ''}
              </div>`;
          })() : ''}
        </div>
        ${pdfHref ? `
          <a href="${esc(pdfHref)}" target="_blank" download class="btn-link-subtle" style="text-decoration:none;">
            ${I.svg('download', '', 17)} Volver a descargar el PDF
          </a>` : ''}`,
      footerHtml: `<button id="btnConfirmApplied" class="btn-primary">${I.svg('check', '', 19)} Ya la envié · Preparar entrevista</button>`,
    };
  }

  // --- SLIDE 7: PRACTICA LA ENTREVISTA ---
  function buildSlide7() {
    const off = state.selectedOffer || {};
    if (state.interviewLoading) {
      return {
        bodyHtml: `
          <div class="glass-card" style="text-align:center; padding:36px 20px;">
            ${I.thinkingOrb('composing', 86)}
            <h1 class="slide-h1" style="margin-top:16px;">Preparando preguntas reales...</h1>
            <p class="slide-lead">Adaptadas al puesto de ${esc(off.title || 'esta vacante')}.</p>
          </div>`,
        footerHtml: `<button class="btn-soft" style="width:100%" disabled>Generando preguntas...</button>`,
      };
    }

    const total = state.interviewQuestions.length;
    const q = total ? state.interviewQuestions[state.interviewIdx % total] : null;
    const ev = state.interviewEval;

    const fcList = state.flashcards || [];
    const fc = fcList.length ? fcList[state.flashIdx % fcList.length] : null;
    const fcStats = state.flashStats || {};

    return {
      bodyHtml: `
        <div class="chip-row" style="gap:8px;">
          <button type="button" class="chip ${state.interviewMode === 'technical' ? 'chip--active' : ''}" data-iv-mode="technical">Entrevista Técnica</button>
          <button type="button" class="chip ${state.interviewMode === 'client_discovery' ? 'chip--active' : ''}" data-iv-mode="client_discovery">Discovery Cliente</button>
          <button type="button" class="chip ${state.interviewMode === 'flashcards' ? 'chip--active' : ''}" data-iv-mode="flashcards">Flashcards (5 min)</button>
          <button type="button" class="chip ${state.interviewMode === 'system_design' ? 'chip--active' : ''}" data-iv-mode="system_design">System Design</button>
          <button type="button" class="chip ${state.interviewMode === 'company_coding' ? 'chip--active' : ''}" data-iv-mode="company_coding">Coding (Empresa)</button>
        </div>

        ${state.interviewMode === 'company_coding' ? `
          <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
            <div>
              <div style="font-weight:800;">Coding por Empresa ${state.lcMatched ? `— ${esc(state.lcMatched)}${state.lcWindow ? ` (${esc(state.lcWindow)})` : ''}` : ''}</div>
              <div class="slide-caption" style="font-size:12.5px;">Problemas recientes más preguntados en entrevistas técnicas con enlace directo a LeetCode.</div>
            </div>
            <div style="display:flex; gap:8px;">
              <input id="lcCompanyInput" type="search" class="field-input" style="flex:1; min-height:42px; font-size:14px;"
                value="${esc(state.lcCompany)}" placeholder="Ej. Amazon, Adobe, Google, Stripe, Uber..." />
              <button id="btnSearchLc" type="button" class="btn-soft" style="min-height:42px; padding:6px 14px;">Buscar</button>
            </div>
            ${state.lcLoading ? `<div class="slide-caption">Consultando problemas...</div>` : (!state.lcAvailable ? `
              <div class="slide-caption" style="font-size:13px; padding:10px; border-radius:10px; background:var(--glass-surface);">
                KB local no sincronizada aún. ${esc(state.lcHint || 'Ejecuta: python tools/sync_leetcode_kb.py --limit-companies 120')}
              </div>` : ((state.lcProblems || []).length ? (state.lcProblems || []).map(p => `
              <div style="padding:11px 12px; border-radius:12px; background:var(--glass-surface); border:1px solid var(--glass-outline); display:flex; flex-direction:column; gap:6px;">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                  <a href="${esc(p.link)}" target="_blank" rel="noopener noreferrer" style="font-weight:800; font-size:14.5px; color:var(--text-main); text-decoration:none;">${esc(p.title)}</a>
                  <span class="pill-badge" style="font-size:11px;">${esc(p.difficulty || 'MEDIUM')} · ${Math.round(Number(p.frequency || 0))}%</span>
                </div>
                ${(p.topics || []).length ? `<div class="chip-row">${(p.topics || []).slice(0, 4).map(t => `<span class="chip" style="font-size:11px; padding:2px 8px;">${esc(t)}</span>`).join('')}</div>` : ''}
              </div>`).join('') : `<div class="slide-caption">Sin resultados para "${esc(state.lcCompany || 'esta empresa')}" (${state.lcTotalCompanies} empresas en índice). Prueba con Amazon, Google, Meta o Adobe.</div>`))}
          </div>` : (state.interviewMode === 'system_design' ? `
          <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
              <div>
                <div style="font-weight:800;">System Design (${state.sdTotal || 762} fichas reales)</div>
                <div class="slide-caption" style="font-size:12.5px;">Bullets reactivos en español e inglés. Busca incluso en Spanglish (ej. &quot;colas pagos&quot;).</div>
              </div>
            </div>
            <div style="display:flex; gap:8px;">
              <input id="sdSearchInput" type="search" class="field-input" style="flex:1; min-height:42px; font-size:14px;"
                value="${esc(state.sdQuery)}" placeholder="Ej. cachear url, colas de pagos, rate limiter..." />
              <button id="btnSearchSd" type="button" class="btn-soft" style="min-height:42px; padding:6px 14px;">Buscar</button>
            </div>
            ${state.sdLoading ? `<div class="slide-caption">Buscando arquitecturas...</div>` : (state.sdCards || []).map((c, sidx) => {
              const es = c.es || {};
              const comps = (es.components || c.components || []).slice(0, 3);
              const botts = (es.bottlenecks || c.bottlenecks || []).slice(0, 2);
              const trades = (es.tradeoffs || c.tradeoffs || []).slice(0, 2);
              const cos = (c.companies || []).slice(0, 4);
              return `
                <div style="padding:12px; border-radius:12px; background:var(--glass-surface); border:1px solid var(--glass-outline); display:flex; flex-direction:column; gap:6px;">
                  <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                    <div style="font-weight:800; font-size:15px;">${esc(c.title || '')}</div>
                    <button type="button" class="btn-soft" data-sd-speak="${sidx}" style="min-height:30px; padding:2px 10px; font-size:12px; flex-shrink:0;">Leer</button>
                  </div>
                  ${cos.length ? `<div class="chip-row">${cos.map(co => `<span class="chip" style="font-size:11.5px; padding:2px 8px;">${esc(co)}</span>`).join('')}</div>` : ''}
                  ${comps.length ? `<div style="font-size:13px;"><strong>Arquitectura:</strong> ${esc(comps.join(' · '))}</div>` : ''}
                  ${botts.length ? `<div style="font-size:13px; color:var(--text-sub);"><strong>Cuellos de botella:</strong> ${esc(botts.join(' · '))}</div>` : ''}
                  ${trades.length ? `<div style="font-size:13px; color:var(--text-sub);"><strong>Trade-offs:</strong> ${esc(trades.join(' · '))}</div>` : ''}
                </div>`;
            }).join('')}
          </div>` : (state.interviewMode === 'flashcards' ? `
          <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
              <span class="pill-badge pill-badge--accent">Racha: ${state.flashStreak}d</span>
              <span class="slide-caption" style="font-size:12px;">Dominadas: ${fcStats.mastered || 0} · Repaso: ${fcStats.review || 0} · Débiles: ${fcStats.weak || 0}</span>
            </div>
            ${state.flashLoading ? `<div class="slide-caption">Cargando tarjetas...</div>` : (fc ? `
              <div style="font-size:12px; font-weight:800; color:var(--accent); text-transform:uppercase;">${esc(fc.topic || 'Tech')}</div>
              <h2 class="slide-h2" style="margin-top:0;">${esc(fc.question)}</h2>
              <div style="display:flex; flex-direction:column; gap:8px;">
                ${(fc.options || []).map((opt, oidx) => {
                  const chosen = state.flashChoice !== null;
                  const isRight = Number(oidx) === Number(fc.correct_index);
                  const isPicked = Number(oidx) === Number(state.flashChoice);
                  const stStyle = !chosen ? '' : (isRight ? 'border-color:var(--ok); background:rgba(16,185,129,0.16);' : (isPicked ? 'border-color:var(--err); background:rgba(239,68,68,0.14);' : ''));
                  return `<button type="button" class="btn-soft" data-fc-opt="${oidx}" style="text-align:left; justify-content:flex-start; min-height:42px; font-size:13.5px; ${stStyle}" ${chosen ? 'disabled' : ''}>${esc(opt)}</button>`;
                }).join('')}
              </div>
              ${state.flashChoice !== null ? `
                <div style="font-size:13.5px; padding:10px; border-radius:10px; background:var(--glass-surface); line-height:1.45;">
                  <strong>Por qué:</strong> ${esc(fc.explanation || '')}
                </div>
                <button id="btnNextFlashcard" type="button" class="btn-primary" style="min-height:42px;">Siguiente tarjeta ${I.svg('arrowRight', '', 16)}</button>
              ` : ''}
            ` : `<button id="btnReloadFlashcards" type="button" class="btn-soft">Cargar mazo de repaso</button>`)}
          </div>` : `

        <div class="glass-card" style="display:flex; flex-direction:column; gap:8px; border-color:${state.walkModeActive ? 'var(--accent)' : 'var(--glass-outline)'};">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <div>
              <div style="font-weight:800;">Modo Caminar (Voz manos libres)</div>
              <div class="slide-caption" style="font-size:12.5px;">Escucha la pregunta, responde hablando y recibe feedback por audio.</div>
            </div>
            ${state.walkModeActive ? `<span class="pill-badge pill-badge--accent">${state.walkModeStep === 'listening' ? 'Escuchando...' : (state.walkModeStep === 'speaking_q' ? 'Leyendo pregunta' : (state.walkModeStep === 'speaking_fb' ? 'Leyendo feedback' : 'Evaluando'))}</span>` : ''}
          </div>
          <div style="display:flex; gap:8px;">
            <button id="btnToggleWalkVoice" type="button" class="${state.walkModeActive ? 'btn-soft' : 'btn-primary'}" style="flex:1; min-height:44px; font-size:14px;">
              ${I.svg('mic', '', 17)} ${state.walkModeActive ? 'Detener simulacro voz' : 'Empezar simulacro por voz'}
            </button>
            <button id="btnSpeakCurrentQ" type="button" class="btn-soft" style="min-height:44px; padding:6px 12px; font-size:13px;">Leer</button>
          </div>
        </div>

        <div style="display:flex; align-items:center; justify-content:space-between;">
          <span class="slide-caption" style="font-weight:800;">Pregunta ${total ? ((state.interviewIdx % total) + 1) : 1} de ${total || 1}</span>
          <div style="display:flex; gap:8px;">
            <button id="btnPrevQ" class="icon-btn" style="width:42px; height:40px;">${I.svg('arrowLeft', '', 18)}</button>
            <button id="btnNextQ" class="icon-btn" style="width:42px; height:40px;">${I.svg('arrowRight', '', 18)}</button>
          </div>
        </div>

        <div class="glass-card">
          <div style="font-size:12px; font-weight:800; color:var(--accent); text-transform:uppercase;">
            Entrevista · ${esc(off.company || 'Simulador')}
          </div>
          <h2 class="slide-h2" style="margin-top:6px;">${esc(q ? q.question : 'Cuéntame un proyecto del que estés especialmente orgulloso y qué impacto tuvo.')}</h2>
        </div>

        <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
          <textarea id="interviewAnswerBox" rows="4" class="field-input" style="min-height:110px; resize:vertical;"
            placeholder="Escribe o dicta cómo responderías...">${esc(state.interviewAnswer)}</textarea>
          <div style="display:flex; gap:8px;">
            <button id="btnEvalAnswer" class="btn-primary" style="min-height:48px;" ${state.interviewEvalLoading ? 'disabled' : ''}>
              ${state.interviewEvalLoading ? 'Analizando...' : 'Ver consejo de mejora'}
            </button>
            <button id="btnDictateVoice" class="btn-soft" style="width:54px; flex-shrink:0;" title="Dictar por voz">
              ${I.svg('mic', '', 20)}
            </button>
          </div>
          <button id="btnDownloadInterviewIcs" type="button" class="btn-soft" style="min-height:40px; font-size:13.5px;">
            ${I.svg('briefcase', '', 16)} Añadir recordatorio al calendario (.ics)
          </button>
          <button id="btnLoadNegotiation" type="button" class="btn-soft" style="min-height:40px; font-size:13.5px;" ${state.negotiationLoading ? 'disabled' : ''}>
            ${I.svg('sliders', '', 16)} ${state.negotiationLoading ? 'Calculando banda...' : 'Playbook de negociación salarial y pitch 30s'}
          </button>
          ${state.recordingVoice ? `<div class="slide-caption" style="color:var(--accent); font-weight:700;">Escuchando tu voz...</div>` : ''}
        </div>

        ${state.negotiationData ? `
          <div class="glass-card" style="display:flex; flex-direction:column; gap:8px;">
            <div style="font-size:13px; font-weight:800; color:var(--accent);">NEGOCIACIÓN · ${esc(state.negotiationData.company || '')}</div>
            <div class="chip-row">
              <span class="chip chip--ok">Objetivo: ${esc(state.negotiationData.target_anchor || '')}</span>
              <span class="chip">Mercado: ${esc(state.negotiationData.market_band || '')}</span>
              <span class="chip">Mínimo: ${esc(state.negotiationData.walk_away || '')}</span>
            </div>
            <div style="font-size:13.5px; line-height:1.45; color:var(--text-sub);">${esc(state.negotiationData.counter_script || '')}</div>
            ${state.negotiationData.elevator_pitch_30s ? `<div style="font-size:13px; padding:8px 10px; border-radius:10px; background:var(--glass-surface);"><strong>Pitch 30s:</strong> ${esc(state.negotiationData.elevator_pitch_30s)}</div>` : ''}
          </div>` : ''}

        ${ev ? `
          <div class="glass-card" style="border-color: var(--ok);">
            <span class="pill-badge pill-badge--ok">Nota: ${Math.round(ev.total_score || 0)} / 100</span>
            <div style="display:flex; flex-direction:column; gap:6px; margin-top:10px;">
              ${(ev.tips || []).slice(0, 3).map(t => `<div style="font-size:14px;">• ${esc(t)}</div>`).join('')}
              ${ev.ai_feedback ? `<div style="font-size:14px; color:var(--text-sub); margin-top:4px;">${esc(ev.ai_feedback)}</div>` : ''}
            </div>
          </div>` : ''}`))} `,
      footerHtml: `<button id="btnBackToHome" class="btn-primary">Buscar otra oferta ${I.svg('arrowRight', '', 19)}</button>`,
    };
  }

  // --- SLIDE 8: MERCADO OCULTO, STARTUPS YC & CRM ---
  function buildSlide8HiddenMarket() {
    const camps = state.hmCompanies || [];
    const created = state.hmCampaign;
    const tabsHtml = `
      <div class="chip-row" style="gap:8px;">
        <button type="button" class="chip ${state.hmTab === 'yc' ? 'chip--active' : ''}" data-hm-tab="yc">${I.svg('sparkles', '', 15)} Startups YC</button>
        <button type="button" class="chip ${state.hmTab === 'spain' ? 'chip--active' : ''}" data-hm-tab="spain">${I.svg('mapPin', '', 15)} España cercano</button>
        <button type="button" class="chip ${state.hmTab === 'crm' ? 'chip--active' : ''}" data-hm-tab="crm">${I.svg('layers', '', 15)} Mi tablero CRM</button>
      </div>`;

    let tabBody = '';
    if (state.hmTab === 'yc') {
      const st = state.ycStats || {};
      const batches = (state.ycFacets && state.ycFacets.batches) || [];
      const inds = (state.ycFacets && state.ycFacets.industries) || [];
      const ycRem = Math.max(0, state.ycTotalFiltered - state.ycOffset);
      tabBody = `
        <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
          <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
            <div>
              <h1 class="slide-h1" style="margin:0;">Startups YC contratando</h1>
              <p class="slide-caption" style="margin:4px 0 0;">Buzones públicos verificados por DNS MX, detección directa de ATS y paso al CRM.</p>
            </div>
            <button id="btnYcSyncNow" type="button" class="btn-soft" style="flex-shrink:0; min-height:38px; padding:6px 10px; font-size:12.5px;" ${state.ycSyncing ? 'disabled' : ''}>
              ${I.svg('refresh', '', 14)} ${state.ycSyncing ? 'Sincronizando...' : 'Actualizar'}
            </button>
          </div>
          ${st.companies ? `
            <div class="chip-row">
              <span class="pill-badge pill-badge--ok">${Number(st.hiring_now || 0).toLocaleString('es-ES')} contratando</span>
              <span class="pill-badge pill-badge--accent">${Number(st.eu_remote || 0).toLocaleString('es-ES')} Europa / Remoto</span>
              <span class="chip">${Number(st.verified_inboxes || 0)} verificadas</span>
            </div>` : ''}
          <div style="position:relative;">
            <input id="ycSearchInput" type="search" class="field-input" style="padding-left:38px;"
              placeholder="Buscar startup, dominio o stack..." value="${esc(state.ycQuery)}" />
            <span style="position:absolute; left:12px; top:50%; transform:translateY(-50%); color:var(--text-muted); pointer-events:none;">
              ${I.svg('search', '', 17)}
            </span>
          </div>
          <div class="chip-row">
            <button id="btnYcChipEu" type="button" class="chip ${state.ycEuRemote ? 'chip--active' : ''}">Europa / Remoto</button>
            <button id="btnYcChipHiring" type="button" class="chip ${state.ycHiringOnly ? 'chip--active' : ''}">Contratando</button>
            <button id="btnYcChipEmail" type="button" class="chip ${state.ycHasEmailOnly ? 'chip--active' : ''}">Con buzón verificado</button>
          </div>
          <div style="display:flex; gap:8px;">
            <select id="ycBatchSelect" class="field-input" style="flex:1; min-height:40px; font-size:13.5px;">
              <option value="">Todos los Batch</option>
              ${batches.map(b => `<option value="${esc(b)}" ${state.ycBatch === b ? 'selected' : ''}>${esc(b)}</option>`).join('')}
            </select>
            <select id="ycIndustrySelect" class="field-input" style="flex:1; min-height:40px; font-size:13.5px;">
              <option value="">Todas las industrias</option>
              ${inds.map(ind => `<option value="${esc(ind)}" ${state.ycIndustry === ind ? 'selected' : ''}>${esc(ind)}</option>`).join('')}
            </select>
          </div>
        </div>

        ${state.ycLoading ? `
          <div class="glass-card" style="text-align:center; padding:26px;">
            ${I.thinkingOrb('searching', 68)}
            <p class="slide-lead" style="margin-top:10px;">Cargando startups YC...</p>
          </div>` : ''}

        ${!state.ycLoading && !state.ycCompanies.length ? `
          <div class="glass-card" style="text-align:center; padding:22px;">
            <div style="font-weight:800;">Sin resultados con esos filtros</div>
            <p class="slide-caption" style="margin-top:6px;">Prueba a desactivar el filtro de buzón o Europa/Remoto.</p>
          </div>` : ''}

        ${!state.ycLoading ? state.ycCompanies.map((c, idx) => {
          const intel = c.contact_intel || null;
          const discovering = state.ycDiscoveringDomain && (state.ycDiscoveringDomain === c.domain || state.ycDiscoveringDomain === c.website);
          const emails = (intel && Array.isArray(intel.emails)) ? intel.emails : [];
          return `
            <div class="glass-card" style="display:flex; flex-direction:column; gap:8px;">
              <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                <div style="min-width:0; flex:1;">
                  <div style="font-size:17px; font-weight:800; line-height:1.25;">${esc(c.name)}</div>
                  <div class="slide-caption" style="font-size:12.5px; margin-top:2px;">
                    ${esc(c.domain || '')}${c.all_locations ? ` · ${esc(c.all_locations)}` : ''}${c.team_size ? ` · ${c.team_size} pers.` : ''}
                  </div>
                </div>
                <div style="display:flex; gap:4px; flex-wrap:wrap; justify-content:flex-end;">
                  ${c.batch ? `<span class="pill-badge pill-badge--accent">${esc(c.batch)}</span>` : ''}
                  ${c.is_hiring ? `<span class="pill-badge pill-badge--ok">Hiring</span>` : ''}
                </div>
              </div>
              ${c.one_liner ? `<p class="slide-caption" style="margin:0; font-size:13.5px; line-height:1.4;">${esc(c.one_liner)}</p>` : ''}
              <div class="chip-row">
                ${c.website ? `<a href="${esc(c.website)}" target="_blank" rel="noopener" class="chip" style="text-decoration:none;">Web ${I.svg('externalLink', '', 12)}</a>` : ''}
                ${c.yc_url ? `<a href="${esc(c.yc_url)}" target="_blank" rel="noopener" class="chip" style="text-decoration:none;">Perfil YC ${I.svg('externalLink', '', 12)}</a>` : ''}
                ${(intel && intel.careers_url) ? `<a href="${esc(intel.careers_url)}" target="_blank" rel="noopener" class="chip chip--ok" style="text-decoration:none;">Careers ${I.svg('externalLink', '', 12)}</a>` : ''}
                ${(intel && intel.x_handle) ? `<a href="${esc('https://x.com/' + intel.x_handle.replace(/^@/, ''))}" target="_blank" rel="noopener" class="chip" style="text-decoration:none;">${esc(intel.x_handle)}</a>` : ''}
              </div>
              ${intel ? `
                <div style="padding:10px; border-radius:12px; background:var(--glass-surface); display:flex; flex-direction:column; gap:8px;">
                  <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; flex-wrap:wrap;">
                    <span class="pill-badge ${intel.mx_verified ? 'pill-badge--ok' : 'pill-badge--warn'}">
                      ${intel.mx_verified ? 'MX verificado' : 'MX sin confirmar'}
                    </span>
                    <span class="slide-caption" style="font-size:12px;">
                      ${intel.ats_provider ? `ATS: ${esc(intel.ats_provider)}` : 'Web oficial auditada'}
                    </span>
                  </div>
                  ${emails.length ? emails.slice(0, 3).map((em, eidx) => `
                    <div style="display:flex; flex-direction:column; gap:4px; border-top:1px solid var(--glass-outline); padding-top:6px;">
                      <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; flex-wrap:wrap;">
                        <strong style="font-size:13.5px; word-break:break-all;">${esc(em.address)}</strong>
                        <span class="chip">${esc(em.role_type || 'careers')}</span>
                      </div>
                      <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
                        <a href="${esc(em.source_url)}" target="_blank" rel="noopener" class="slide-caption" style="font-size:12px;">Ver fuente</a>
                        <button type="button" class="btn-soft" style="min-height:32px; padding:4px 8px; font-size:12px;" data-yc-copy="${idx}:${eidx}">Copiar</button>
                        <button type="button" class="btn-soft" style="min-height:32px; padding:4px 8px; font-size:12px;" data-yc-crm="${idx}:${eidx}">${I.svg('mail', '', 13)} Pasar al CRM</button>
                      </div>
                    </div>`).join('') : `
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
                      <span class="slide-caption" style="font-size:12.5px;">Sin buzón corporativo público (usa Careers o X).</span>
                      <button type="button" class="btn-soft" style="min-height:34px; padding:4px 10px; font-size:12.5px;" data-yc-crm="${idx}:-1">+ Seguir en CRM</button>
                    </div>`}
                  ${(intel.ats_provider && intel.ats_token) ? `
                    <button type="button" class="btn-soft" style="min-height:36px; font-size:12.5px;" data-yc-add-ats="${idx}">
                      ${I.svg('shieldCheck', '', 14)} Añadir ofertas de ${esc(c.name)} (${esc(intel.ats_provider)}) al radar
                    </button>` : ''}
                </div>` : ''}
              <div style="display:flex; gap:8px;">
                <button type="button" class="btn-soft" style="flex:1; min-height:38px; font-size:13px;" data-yc-discover="${idx}" ${discovering ? 'disabled' : ''}>
                  ${I.svg('shieldCheck', '', 15)} ${discovering ? 'Verificando MX y web...' : (intel ? 'Re-verificar contacto' : 'Verificar contacto y MX')}
                </button>
                ${!intel ? `<button type="button" class="btn-soft" style="min-height:38px; font-size:13px;" data-yc-crm="${idx}:-1">+ CRM</button>` : ''}
              </div>
            </div>`;
        }).join('') : ''}

        ${(!state.ycLoading && ycRem > 0) ? `
          <button id="btnYcLoadMore" type="button" class="btn-primary" ${state.ycLoadingMore ? 'disabled' : ''}>
            ${state.ycLoadingMore ? 'Cargando más...' : `Cargar más startups (${ycRem.toLocaleString('es-ES')} restantes)`}
          </button>` : ''}`;
    } else if (state.hmTab === 'spain') {
      tabBody = `
        <div class="glass-card">
          <h1 class="slide-h1">Escribir a empresas sin oferta</h1>
          <p class="slide-lead">Te ayudo a preparar correos personalizados en borrador para empresas tecnológicas cercanas en España.</p>
          <div style="display:flex; flex-direction:column; gap:10px; margin-top:14px;">
            <input id="hmRoleInput" type="text" class="field-input" value="${esc(state.hmRole)}" placeholder="Puesto que buscas..." />
            <input id="hmCityInput" type="text" class="field-input" value="${esc(state.hmCity)}" placeholder="Ciudad (ej. Madrid, Barcelona...)" />
            <button id="btnHmPreview" class="btn-primary" ${state.hmPreviewLoading ? 'disabled' : ''}>
              ${I.svg('search', '', 18)} ${state.hmPreviewLoading ? 'Buscando...' : 'Buscar empresas cercanas'}
            </button>
          </div>
        </div>

        ${camps.length && !created ? `
          <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
            <div style="font-weight:800;">${camps.length} empresas encontradas</div>
            ${camps.slice(0, 6).map(c => `
              <div style="display:flex; justify-content:space-between; align-items:center; padding:8px 0; border-bottom:1px solid var(--glass-outline);">
                <div>
                  <div style="font-weight:700;">${esc(c.name)}</div>
                  <div class="slide-caption" style="font-size:12px;">${esc((c.cities || []).join(', ') || state.hmCity)}</div>
                </div>
                <span class="pill-badge pill-badge--accent">${esc(c.sector || 'Tech')}</span>
              </div>
            `).join('')}
            <button id="btnHmCreateDrafts" class="btn-primary">${I.svg('mail', '', 18)} Crear borradores listos para revisar</button>
          </div>` : ''}

        ${created ? `
          <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
            <span class="pill-badge pill-badge--ok">${I.svg('check', '', 15)} Borradores creados</span>
            <p class="slide-caption" style="margin:0;">Descarga cada archivo para abrirlo en tu correo o gestiona la campaña en tu tablero CRM:</p>
            ${(created.items || []).slice(0, 6).map(it => {
              const emlUrl = buildUrl('/api/campaigns/' + encodeURIComponent(created.slug) + '/eml?company=' + encodeURIComponent(it.company_id || it.company));
              return `
                <a href="${esc(emlUrl)}" download class="btn-soft" style="justify-content:space-between; text-decoration:none;">
                  <span>${esc(it.company)}</span>
                  ${I.svg('download', '', 18)}
                </a>`;
            }).join('')}
            <button id="btnOpenCreatedInCrm" type="button" class="btn-primary">${I.svg('layers', '', 17)} Abrir en Mi tablero CRM</button>
          </div>` : ''}`;
    } else {
      const campList = state.crmCampaigns || [];
      const active = state.crmActiveCampaign;
      const allItems = (active && Array.isArray(active.items)) ? active.items : [];
      const bySt = (active && active.stats && active.stats.by_status) || {};
      const shownItems = allItems.filter(it => state.crmStatusFilter === 'all' || it.status === state.crmStatusFilter);
      const exportUrl = active ? buildUrl('/api/campaigns/' + encodeURIComponent(active.slug) + '/export.csv') : '';
      const statusLabels = [
        { id: 'all', label: 'Todos (' + allItems.length + ')' },
        { id: 'ready', label: 'Listo (' + (bySt.ready || 0) + ')' },
        { id: 'sent_manual', label: 'Enviado (' + (bySt.sent_manual || 0) + ')' },
        { id: 'replied', label: 'Respuesta (' + (bySt.replied || 0) + ')' },
        { id: 'interview', label: 'Entrevista (' + (bySt.interview || 0) + ')' },
        { id: 'excluded', label: 'Descartado (' + (bySt.excluded || 0) + ')' },
      ];
      tabBody = `
        <div class="glass-card" style="display:flex; flex-direction:column; gap:10px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
            <div>
              <h1 class="slide-h1" style="margin:0;">Mi tablero CRM</h1>
              <p class="slide-caption" style="margin:4px 0 0;">Seguimiento 1-a-1 de candidaturas espontáneas y startups verificadas.</p>
            </div>
            ${active ? `
              <a href="${esc(exportUrl)}" download class="btn-soft" style="min-height:38px; padding:6px 12px; font-size:13px; text-decoration:none;">
                ${I.svg('download', '', 15)} Exportar CSV
              </a>` : ''}
          </div>
          ${campList.length ? `
            <select id="crmCampaignSelect" class="field-input" style="min-height:42px; font-size:13.5px;">
              ${campList.map(cm => `<option value="${esc(cm.slug)}" ${active && active.slug === cm.slug ? 'selected' : ''}>${esc(cm.role_title || cm.slug)} · ${esc(cm.city || '')}</option>`).join('')}
            </select>` : ''}
          ${active ? `
            <div class="chip-row">
              ${statusLabels.map(s => `<button type="button" class="chip ${state.crmStatusFilter === s.id ? 'chip--active' : ''}" data-crm-filter="${s.id}">${esc(s.label)}</button>`).join('')}
            </div>` : ''}
        </div>

        ${state.crmLoading ? `
          <div class="glass-card" style="text-align:center; padding:26px;">
            ${I.thinkingOrb('composing', 64)}
            <p class="slide-lead" style="margin-top:10px;">Cargando campañas...</p>
          </div>` : ''}

        ${!state.crmLoading && !active ? `
          <div class="glass-card" style="text-align:center; padding:24px;">
            <div style="font-weight:800;">Aún no tienes campañas activas</div>
            <p class="slide-caption" style="margin-top:6px;">Añade una startup desde la pestaña Startups YC o crea borradores en España cercano.</p>
          </div>` : ''}

        ${(!state.crmLoading && active) ? shownItems.map(it => {
          const emlUrl = buildUrl('/api/campaigns/' + encodeURIComponent(active.slug) + '/eml?company=' + encodeURIComponent(it.company_id || it.company));
          return `
            <div class="glass-card" style="display:flex; flex-direction:column; gap:8px;">
              <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                <div style="min-width:0; flex:1;">
                  <div style="font-weight:800; font-size:16px;">${esc(it.company)}</div>
                  <div class="slide-caption" style="font-size:12.5px;">
                    ${esc(it.batch || it.sector || '')}${it.to_email ? ` · ${esc(it.to_email)}` : ''}
                  </div>
                </div>
                ${it.mx_verified ? `<span class="pill-badge pill-badge--ok">MX</span>` : ''}
              </div>
              <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
                <select class="field-input" style="flex:1; min-width:135px; min-height:38px; font-size:13px;" data-crm-status="${esc(it.company_id)}">
                  ${['draft', 'ready', 'sent_manual', 'replied', 'interview', 'excluded'].map(stOpt => `
                    <option value="${stOpt}" ${it.status === stOpt ? 'selected' : ''}>${esc(stOpt)}</option>
                  `).join('')}
                </select>
                ${it.mailto_url ? `<a href="${esc(it.mailto_url)}" class="btn-soft" style="min-height:38px; padding:6px 10px; font-size:12.5px; text-decoration:none;">${I.svg('mail', '', 14)} Abrir correo</a>` : ''}
                <a href="${esc(emlUrl)}" download class="btn-soft" style="min-height:38px; padding:6px 10px; font-size:12.5px; text-decoration:none;">${I.svg('download', '', 14)} .eml</a>
              </div>
            </div>`;
        }).join('') : ''}`;
    }

    return {
      bodyHtml: tabsHtml + tabBody,
      footerHtml: `<button id="btnBackSlide2" class="btn-soft" style="width:100%;">${I.svg('arrowLeft', '', 18)} Volver al inicio</button>`,
    };
  }

  // --- Bottom Sheet del Mapa ---
  function renderBottomSheet() {
    const el = document.getElementById('bottomSheet');
    if (!el) return;
    if (!state.sheetOpen) {
      el.classList.remove('open');
      return;
    }
    el.classList.add('open');
    document.getElementById('sheetTitle').textContent = state.sheetTitle || 'Ofertas en esta zona';
    const body = document.getElementById('sheetBody');
    if (state.sheetLoading) {
      body.innerHTML = `<div style="text-align:center; padding:24px;">${I.thinkingOrb('searching', 64)}<p class="slide-caption" style="margin-top:8px;">Cargando ofertas...</p></div>`;
      return;
    }
    if (!state.sheetOffers.length) {
      body.innerHTML = state.sheetMode === 'favorites'
        ? `<div class="glass-card"><div style="font-weight:700;">Aún no tienes ofertas guardadas.</div><p class="slide-caption">Toca el corazón en cualquier oferta para tenerla siempre a mano.</p></div>`
        : `<div class="glass-card"><div style="font-weight:700;">Sin ofertas visibles con el filtro actual.</div><p class="slide-caption">Prueba a quitar el texto del buscador.</p></div>`;
      return;
    }
    const hasClosedFav = state.sheetMode === 'favorites' && state.sheetOffers.some(x => x.link_status === 'closed');
    const favActionsHtml = state.sheetMode === 'favorites' ? `
      <div style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:10px;">
        <button id="btnCheckFavLinks" class="btn-soft" style="flex:1; min-height:40px; font-size:13.5px;" ${state.checkingFavLinks ? 'disabled' : ''}>
          ${I.svg('refresh', '', 15)} ${state.checkingFavLinks ? 'Comprobando...' : 'Comprobar enlaces'}
        </button>
        ${state.sheetOffers.length >= 2 ? `
          <button id="btnCompareFavs" class="btn-soft" style="min-height:40px; font-size:13.5px;">
            ${I.svg('sliders', '', 15)} Comparar
          </button>` : ''}
        ${hasClosedFav ? `
          <button id="btnPruneFavLinks" class="btn-soft" style="min-height:40px; font-size:13.5px; color:var(--err); border-color:var(--err);">
            ${I.svg('x', '', 15)} Limpiar caducadas
          </button>` : ''}
      </div>
      ${(state.compareResult && Array.isArray(state.compareResult.comparison)) ? `
        <div class="glass-card" style="padding:12px; margin-bottom:10px; display:flex; flex-direction:column; gap:6px;">
          <div style="font-size:12.5px; font-weight:800; color:var(--accent);">COMPARATIVA OBJETIVA (TOP ${state.compareResult.comparison.length})</div>
          ${state.compareResult.comparison.map((c, ci) => `
            <div style="font-size:12.5px; display:flex; justify-content:space-between; gap:8px; border-bottom:1px solid var(--glass-outline); padding-bottom:4px;">
              <span style="min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${ci === 0 ? '★ ' : ''}${esc(c.company)} — ${esc(c.title)} (${esc(c.modality)})</span>
              <strong style="flex-shrink:0; color:var(--ok);">${c.comparison_score} pts</strong>
            </div>`).join('')}
        </div>` : ''}` : '';

    const sheetRemaining = state.sheetMode === 'zone' ? Math.max(0, state.sheetTotalVisible - state.sheetOffset) : 0;
    const sheetLoadMoreHtml = sheetRemaining > 0 ? `
      <button id="btnLoadMoreSheet" class="btn-primary" style="width:100%; min-height:46px; margin-top:4px;" ${state.sheetLoadingMore ? 'disabled' : ''}>
        ${state.sheetLoadingMore ? 'Cargando más ofertas...' : `Cargar más ofertas (${sheetRemaining.toLocaleString('es-ES')} restantes)`}
      </button>` : '';

    body.innerHTML = favActionsHtml + state.sheetOffers.map((o, idx) => {
      const mPct = Math.round(Number(o.unified_match_pct || o.rank_score || 75));
      const fav = isFavorite(o);
      const sSal = formatSalary(o.salary);
      const stLabel = o.link_status === 'live' ? 'Activa' : (o.link_status === 'closed' ? 'Caducada' : (o.link_status === 'unreachable' ? 'Sin confirmar' : ''));
      const stClass = o.link_status === 'live' ? 'pill-badge pill-badge--ok' : (o.link_status === 'closed' ? 'pill-badge pill-badge--warn' : 'chip');
      return `
        <div class="glass-card" style="padding:14px; display:flex; flex-direction:column; gap:10px;">
          <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
            <div style="min-width:0; flex:1;">
              <div style="font-size:16px; font-weight:800; line-height:1.25;">${esc(o.title || 'Oferta')}</div>
              <div class="slide-caption" style="margin-top:2px;">${esc(o.company || 'Empresa')} · ${esc(o.hiring_jurisdiction || o.location || 'Remoto')}</div>
            </div>
            <div style="display:flex; align-items:center; gap:6px; flex-shrink:0;">
              <span class="pill-badge pill-badge--ok">${mPct}%</span>
              <button class="icon-btn" data-sheet-fav="${idx}" style="width:34px; height:34px; color:${fav ? 'var(--accent)' : 'var(--text-muted)'};" aria-label="Guardar en favoritos">
                ${I.svg(fav ? 'heartFilled' : 'heart', '', 17)}
              </button>
            </div>
          </div>
          ${(o.is_new_3d || stLabel || sSal || o.ghost_reason || (o.dealbreaker_violations && o.dealbreaker_violations.length) || o.is_recruiter) ? `
            <div class="chip-row">
              ${o.is_new_24h ? `<span class="pill-badge pill-badge--ok">Últimas 24h</span>` : (o.is_new_3d ? `<span class="pill-badge pill-badge--ok">Nueva · ${Number(o.new_days_left || 3)}d</span>` : '')}
              ${(o.age_days != null && Number(o.age_days) > 21) ? `<span class="pill-badge pill-badge--warn">&gt;21d (antigua)</span>` : ''}
              ${o.deadline ? `<span class="chip">Plazo: ${esc(o.deadline)}</span>` : ''}
              ${stLabel ? `<span class="${stClass}">${stLabel}</span>` : ''}
              ${sSal ? `<span class="chip chip--ok">${esc(sSal)}</span>` : ''}
              ${o.is_recruiter ? `<span class="pill-badge pill-badge--warn">Intermediario</span>` : ''}
              ${o.ghost_reason ? `<span class="pill-badge pill-badge--warn">${esc(o.ghost_reason)}</span>` : ''}
              ${(o.scam_signals && o.scam_signals.length) ? `<span class="pill-badge pill-badge--warn" style="border-color:var(--err); color:var(--err);">${esc(o.scam_signals[0])}</span>` : ''}
              ${(o.dealbreaker_violations && o.dealbreaker_violations.length) ? `<span class="pill-badge pill-badge--warn">${esc(o.dealbreaker_violations[0])}</span>` : ''}
            </div>` : ''}
          <button class="btn-primary" style="min-height:44px; font-size:14px;" data-sheet-idx="${idx}">
            Ver oferta y encaje ${I.svg('arrowRight', '', 17)}
          </button>
        </div>`;
    }).join('') + sheetLoadMoreHtml;

    const bLoadMoreSheet = document.getElementById('btnLoadMoreSheet');
    if (bLoadMoreSheet) bLoadMoreSheet.onclick = () => { if (state.sheetMeta) openZoneSheet(state.sheetMeta, true); };

    const bCheckFav = document.getElementById('btnCheckFavLinks');
    if (bCheckFav) bCheckFav.onclick = checkFavoriteLinksNow;
    const bCompareFav = document.getElementById('btnCompareFavs');
    if (bCompareFav) bCompareFav.onclick = compareFavoritesNow;
    const bPruneFav = document.getElementById('btnPruneFavLinks');
    if (bPruneFav) bPruneFav.onclick = pruneClosedFavoritesNow;
    body.querySelectorAll('[data-sheet-idx]').forEach(btn => {
      btn.onclick = () => {
        const idx = Number(btn.getAttribute('data-sheet-idx'));
        const off = state.sheetOffers[idx];
        if (off) selectOfferAndInspect(off, state.sheetOffers, idx);
      };
    });
    body.querySelectorAll('[data-sheet-fav]').forEach(btn => {
      btn.onclick = () => {
        const idx = Number(btn.getAttribute('data-sheet-fav'));
        const off = state.sheetOffers[idx];
        if (off) toggleFavoriteOffer(off);
      };
    });
  }

  // --- Cajón lateral Ajustes ---
  function renderDrawer() {
    const ov = document.getElementById('settingsOverlay');
    if (!ov) return;
    if (!state.drawerOpen) {
      ov.classList.remove('open');
      return;
    }
    ov.classList.add('open');

    const ai = state.aiStatus || {};
    const cloud = ai.cloud_api || {};
    const cloudProv = cloud.provider || 'nvidia_nim';
    const cloudConfigured = Boolean(cloud.configured);
    const cloudLabel = cloud.provider_name || 'NVIDIA NIM';
    const sy = state.syncStatus || {};
    const syOffers = sy.total_deduped || sy.total_offers || state.mapTotalOffers;
    const db = state.dealbreakers || {};
    const pSum = state.pipelineSummary || {};
    const funnel = pSum.funnel || {};
    const actToday = pSum.actions_today || {};
    const actionItems = Array.isArray(actToday.items) ? actToday.items : [];
    const stg = state.drawerSettings || {};
    const discordUrl = String(stg.discord_webhook_url || '');
    const dreamList = Array.isArray(stg.dream_companies) ? stg.dream_companies.join(', ') : '';
    const savedToken = localStorage.getItem('autojob_api_token') || '';
    const body = document.getElementById('drawerBody');
    const savedUrl = getServerUrl();

    body.innerHTML = `
      <div class="glass-card" style="padding:14px; display:flex; flex-direction:column; gap:8px;">
        <div style="font-weight:800; display:flex; align-items:center; justify-content:space-between;">
          <span style="display:flex; align-items:center; gap:8px;">${I.svg('sparkles', '', 18)} Qué hacer hoy</span>
          <span class="pill-badge pill-badge--accent">${actionItems.length}</span>
        </div>
        ${(state.marketTrends && state.marketTrends.ok) ? `
          <div class="slide-caption" style="font-size:12px;">
            Tendencia: <strong>${state.marketTrends.remote_pct}%</strong> remoto · Top: ${esc((state.marketTrends.top_skills || []).slice(0, 4).map(x => x.skill).join(', '))}
          </div>` : ''}
        <div style="display:grid; grid-template-columns:repeat(4,1fr); gap:6px; text-align:center;">
          <div style="padding:6px 4px; border-radius:10px; background:var(--glass-surface);">
            <div style="font-size:15px; font-weight:800;">${funnel.favorites ?? state.favorites.length}</div>
            <div class="slide-caption" style="font-size:10.5px;">Favs</div>
          </div>
          <div style="padding:6px 4px; border-radius:10px; background:var(--glass-surface);">
            <div style="font-size:15px; font-weight:800;">${funnel.applied ?? 0}</div>
            <div class="slide-caption" style="font-size:10.5px;">Enviadas</div>
          </div>
          <div style="padding:6px 4px; border-radius:10px; background:var(--glass-surface);">
            <div style="font-size:15px; font-weight:800;">${funnel.interview ?? 0}</div>
            <div class="slide-caption" style="font-size:10.5px;">Entrev.</div>
          </div>
          <div style="padding:6px 4px; border-radius:10px; background:var(--glass-surface);">
            <div style="font-size:15px; font-weight:800;">${funnel.offer ?? 0}</div>
            <div class="slide-caption" style="font-size:10.5px;">Ofertas</div>
          </div>
        </div>
        ${actionItems.length ? `
          <div style="display:flex; flex-direction:column; gap:4px; margin-top:2px;">
            ${actionItems.slice(0, 3).map(a => `<div style="font-size:12.5px; color:var(--text-sub);">• ${esc(a.label || '')}</div>`).join('')}
          </div>` : `<div class="slide-caption" style="font-size:12px;">Todo al día: guarda ofertas o registra un envío.</div>`}
      </div>

      <div class="glass-card" style="padding:14px;">
        <div style="display:flex; align-items:center; justify-content:space-between;">
          <div style="font-weight:800; display:flex; align-items:center; gap:8px;">${I.svg('heartFilled', '', 18)} Mis favoritos</div>
          <span class="pill-badge pill-badge--accent">${state.favorites.length}</span>
        </div>
        ${state.favorites.length ? `
          <div style="margin-top:10px; display:flex; flex-direction:column; gap:6px;">
            ${state.favorites.slice(0, 5).map((f, idx) => `
              <div style="display:flex; align-items:center; gap:6px;">
                <button data-drawer-fav-idx="${idx}" style="flex:1; min-width:0; background:none; border:none; padding:4px 0; text-align:left; cursor:pointer; color:inherit; font-size:13px; display:flex; justify-content:space-between; gap:8px;">
                  <span style="font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(f.title || 'Oferta')}</span>
                  <span class="slide-caption" style="font-size:12px; flex-shrink:0;">${esc(f.company || '')}</span>
                </button>
                <button data-drawer-fav-prio="${idx}" title="Cambiar prioridad (1-5)"
                  style="flex-shrink:0; border:1px solid var(--glass-outline); background:var(--glass-surface); color:var(--accent); border-radius:999px; font-size:11px; font-weight:800; padding:2px 7px; cursor:pointer;">
                  P${Number(f.priority || 3)}
                </button>
              </div>`).join('')}
          </div>` : `<div class="slide-caption" style="margin-top:6px;">Guarda puestos con el corazón para revisarlos luego.</div>`}
      </div>

      <div class="glass-card" style="padding:14px;">
        <div style="display:flex; align-items:center; justify-content:space-between;">
          <div style="font-weight:800; display:flex; align-items:center; gap:8px;">${I.svg('briefcase', '', 18)} Mis candidaturas</div>
          <span class="pill-badge pill-badge--accent">${state.trackerRows.length}</span>
        </div>
        ${state.trackerRows.length ? `
          <div style="margin-top:10px; display:flex; flex-direction:column; gap:6px;">
            ${state.trackerRows.slice(0, 4).map(r => `
              <div style="font-size:13px; display:flex; justify-content:space-between; gap:8px;">
                <span style="font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(r.company || r.Company || '')}</span>
                <span class="slide-caption" style="font-size:12px;">${esc(r.status || r.Status || 'registrada')}</span>
              </div>`).join('')}
          </div>` : `<div class="slide-caption" style="margin-top:6px;">Aún no has marcado envíos.</div>`}
      </div>

      <div class="glass-card" style="padding:14px; display:flex; flex-direction:column; gap:8px;">
        <div style="font-weight:800; display:flex; align-items:center; gap:8px;">${I.svg('cpu', '', 18)} Inteligencia Artificial</div>
        <div class="slide-caption">Activa: <strong>${esc(cloudLabel)}</strong> ${cloudConfigured ? '<span style="color:var(--ok);font-weight:700;">(clave activa)</span>' : '(sin clave)'}</div>
        <select id="drawerAiProvider" class="field-input" style="min-height:42px; font-size:14px;">
          <option value="nvidia_nim" ${cloudProv === 'nvidia_nim' ? 'selected' : ''}>NVIDIA NIM (Recomendado)</option>
          <option value="openai" ${cloudProv === 'openai' ? 'selected' : ''}>OpenAI</option>
          <option value="groq" ${cloudProv === 'groq' ? 'selected' : ''}>Groq</option>
          <option value="openrouter" ${cloudProv === 'openrouter' ? 'selected' : ''}>OpenRouter</option>
        </select>
        <input id="drawerAiKeyInput" type="password" class="field-input" style="min-height:42px; font-size:14px;"
          placeholder="${esc(cloud.masked_key || 'Pega una nueva API Key (opcional)')}" />
        <button id="btnDrawerSaveAi" class="btn-soft" style="min-height:42px; font-size:14px;">Guardar y probar IA</button>
      </div>

      <div class="glass-card" style="padding:14px; display:flex; flex-direction:column; gap:8px;">
        <div style="font-weight:800; display:flex; align-items:center; gap:8px;">${I.svg('layers', '', 18)} Fuentes de empleo</div>
        <div class="slide-caption">${syOffers ? `${syOffers} ofertas sincronizadas · cada 4 h` : 'Actualización automática cada 4 horas'}</div>
        ${(() => {
          const docList = (state.portalDoctor && Array.isArray(state.portalDoctor.portals)) ? state.portalDoctor.portals : [];
          const okCount = docList.filter(p => p.enabled && p.status === 'ok').length;
          const warnCount = docList.filter(p => p.enabled && (p.status === 'error' || p.status === 'degraded')).length;
          if (!docList.length) return '';
          return `
            <div class="slide-caption" style="font-size:12.5px;">Diagnóstico: <strong>${okCount}</strong> activas · <strong>${warnCount}</strong> con aviso</div>
            <button id="btnToggleDoctor" class="btn-soft" style="min-height:36px; font-size:13px;">
              ${state.doctorOpen ? 'Ocultar diagnóstico' : 'Ver diagnóstico de fuentes'}
            </button>
            ${state.doctorOpen ? `
              <div style="display:flex; flex-direction:column; gap:4px; max-height:170px; overflow-y:auto; padding-top:4px;">
                ${docList.filter(p => p.enabled).map(p => `
                  <div style="font-size:12px; display:flex; justify-content:space-between; gap:6px; border-bottom:1px solid var(--glass-outline); padding-bottom:3px;">
                    <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(p.name)}</span>
                    <span style="color:${p.status === 'ok' ? 'var(--ok)' : (p.status === 'error' ? 'var(--err)' : 'var(--text-muted)')}; font-weight:700; flex-shrink:0;">${esc(p.status)} (${p.total_seen})</span>
                  </div>`).join('')}
              </div>` : ''}`;
        })()}
        <button id="btnDrawerSync" class="btn-soft" style="min-height:42px; font-size:14px;">
          ${I.svg('refresh', '', 16)} Actualizar ofertas ahora
        </button>
      </div>

      <div class="glass-card" style="padding:14px; display:flex; flex-direction:column; gap:8px;">
        <div style="font-weight:800; display:flex; align-items:center; gap:8px;">${I.svg('sliders', '', 18)} Mis reglas innegociables</div>
        <input id="drawerMinSalary" type="number" class="field-input" style="min-height:42px; font-size:14px;"
          value="${esc(db.min_salary_eur || '')}" placeholder="Salario mínimo anual € (opcional)" />
        <input id="drawerBlockedCos" type="text" class="field-input" style="min-height:42px; font-size:14px;"
          value="${esc(Array.isArray(db.blocked_companies) ? db.blocked_companies.join(', ') : '')}" placeholder="Empresas a evitar (separadas por coma)" />
        <label style="display:flex; align-items:center; gap:8px; font-size:14px; cursor:pointer;">
          <input id="drawerNoOnsite" type="checkbox" ${db.no_onsite ? 'checked' : ''} /> Evitar ofertas 100 % presenciales
        </label>
        <button id="btnDrawerSaveRules" class="btn-soft" style="min-height:42px; font-size:14px;">Guardar reglas</button>
        <button id="btnDrawerResetFeedback" class="btn-soft" style="min-height:38px; font-size:13px;">Reiniciar aprendizaje de swipes</button>
      </div>

      <div class="glass-card" style="padding:14px; display:flex; flex-direction:column; gap:8px;">
        <div style="font-weight:800; display:flex; align-items:center; gap:8px;">${I.svg('mail', '', 18)} Alertas Discord (Dream Companies)</div>
        <input id="drawerDiscordUrl" type="url" class="field-input" style="min-height:42px; font-size:13.5px;"
          value="${esc(discordUrl)}" placeholder="https://discord.com/api/webhooks/..." />
        <input id="drawerDreamCompanies" type="text" class="field-input" style="min-height:42px; font-size:13.5px;"
          value="${esc(dreamList)}" placeholder="Empresas soñadas (ej. Stripe, Mistral, Canonical)" />
        <div style="display:flex; gap:8px;">
          <button id="btnDrawerSaveAlerts" class="btn-soft" style="flex:1; min-height:40px; font-size:13.5px;">Guardar alertas</button>
          <button id="btnDrawerTestAlert" class="btn-soft" style="min-height:40px; font-size:13.5px;">Probar</button>
        </div>
      </div>

      <div class="glass-card" style="padding:14px; display:flex; flex-direction:column; gap:8px;">
        <div style="font-weight:800; display:flex; align-items:center; gap:8px;">${I.svg('wifi', '', 18)} Servidor remoto / PC</div>
        <div class="slide-caption" style="color:${state.healthOk ? 'var(--ok)' : 'var(--err)'}; font-weight:700;">${esc(state.healthText)}</div>
        <input id="drawerServerUrl" type="url" class="field-input" style="min-height:42px; font-size:14px;"
          value="${esc(savedUrl)}" placeholder="https://tu-servidor.ts.net o http://127.0.0.1:8931" />
        <input id="drawerApiToken" type="password" class="field-input" style="min-height:42px; font-size:14px;"
          value="${esc(savedToken)}" placeholder="Token Bearer (AUTOJOB_API_TOKEN)" />
        <div style="display:flex; gap:8px;">
          <button id="btnDrawerSaveServer" class="btn-soft" style="flex:1; min-height:42px; font-size:14px;">Conectar</button>
          <button id="btnDrawerUsb" class="btn-soft" style="min-height:42px; font-size:13px;">USB Local</button>
        </div>
      </div>

      <div class="glass-card" style="padding:14px; display:flex; flex-direction:column; gap:8px;">
        <div style="font-weight:800; display:flex; align-items:center; gap:8px;">${I.svg('externalLink', '', 18)} Portfolio Web (1 clic)</div>
        <div class="slide-caption">Genera una página HTML estática lista para publicar con tu perfil y proyectos.</div>
        <button id="btnDownloadPortfolio" class="btn-soft" style="min-height:40px; font-size:14px;">Descargar mi Portfolio (.html)</button>
        <button id="btnExportAutofill" class="btn-soft" style="min-height:40px; font-size:14px;">Exportar perfil Autofill (Chrome)</button>
      </div>

      <a href="/classic" class="btn-link-subtle" style="text-decoration:none; font-size:14px;">
        Abrir vista avanzada de escritorio
      </a>`;

    body.querySelectorAll('[data-drawer-fav-idx]').forEach(btn => {
      btn.onclick = () => {
        const idx = Number(btn.getAttribute('data-drawer-fav-idx'));
        const off = state.favorites[idx];
        if (off) {
          closeSettingsDrawer();
          selectOfferAndInspect(off, state.favorites, idx);
        }
      };
    });
    body.querySelectorAll('[data-drawer-fav-prio]').forEach(btn => {
      btn.onclick = async () => {
        const idx = Number(btn.getAttribute('data-drawer-fav-prio'));
        const off = state.favorites[idx];
        if (!off) return;
        const curr = Number(off.priority || 3);
        const next = curr >= 5 ? 1 : curr + 1;
        try {
          const res = await api('/api/favorites/priority', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ key: offerFavKey(off), priority: next }),
          });
          if (res && Array.isArray(res.favorites)) setFavoritesState(res.favorites);
          showToast('Prioridad P' + next);
          renderDrawer();
        } catch (e) {
          showToast('Error: ' + e.message);
        }
      };
    });
    const bSaveAl = document.getElementById('btnDrawerSaveAlerts');
    if (bSaveAl) {
      bSaveAl.onclick = async () => {
        const wurl = (document.getElementById('drawerDiscordUrl').value || '').trim();
        const dreams = (document.getElementById('drawerDreamCompanies').value || '').trim();
        try {
          const res = await api('/api/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ discord_webhook_url: wurl, dream_companies: dreams }),
          });
          if (res) state.drawerSettings = res;
          showToast('Alertas Discord guardadas');
        } catch (e) {
          showToast('Error: ' + e.message);
        }
      };
    }
    const bTestAl = document.getElementById('btnDrawerTestAlert');
    if (bTestAl) {
      bTestAl.onclick = async () => {
        const wurl = (document.getElementById('drawerDiscordUrl').value || '').trim();
        try {
          await api('/api/notifications/test', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ webhook_url: wurl }),
          });
          showToast('Alerta de prueba enviada a Discord');
        } catch (e) {
          showToast('Error enviando prueba: ' + e.message);
        }
      };
    }
    document.getElementById('btnDrawerSaveAi').onclick = saveAiKeyFromDrawer;
    document.getElementById('btnDrawerSync').onclick = triggerPortalSyncNow;
    const bDoc = document.getElementById('btnToggleDoctor');
    if (bDoc) bDoc.onclick = () => { state.doctorOpen = !state.doctorOpen; renderDrawer(); };
    const bResetFb = document.getElementById('btnDrawerResetFeedback');
    if (bResetFb) {
      bResetFb.onclick = async () => {
        try {
          await api('/api/feedback/reset', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
          showToast('Aprendizaje reiniciado');
        } catch (e) {
          showToast('Error: ' + e.message);
        }
      };
    }
    document.getElementById('btnDrawerSaveRules').onclick = async () => {
      const minSal = Number(document.getElementById('drawerMinSalary').value || 0);
      const blocked = document.getElementById('drawerBlockedCos').value || '';
      const noOnsite = Boolean(document.getElementById('drawerNoOnsite').checked);
      try {
        const res = await api('/api/preferences/dealbreakers', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ min_salary_eur: minSal, blocked_companies: blocked, no_onsite: noOnsite }),
        });
        if (res && res.dealbreakers) state.dealbreakers = res.dealbreakers;
        showToast('Reglas guardadas');
      } catch (e) {
        showToast('Error guardando reglas: ' + e.message);
      }
    };
    document.getElementById('btnDrawerSaveServer').onclick = () => saveServerConnection(null);
    document.getElementById('btnDrawerUsb').onclick = () => saveServerConnection('http://127.0.0.1:8931');
    const bPortf = document.getElementById('btnDownloadPortfolio');
    if (bPortf) bPortf.onclick = downloadPortfolioHtml;
    const bAutofill = document.getElementById('btnExportAutofill');
    if (bAutofill) bAutofill.onclick = downloadAutofillProfile;
  }

  // --- Enlace de eventos de cada diapositiva ---
  function wireSlideEvents() {
    const fileInp = document.getElementById('hiddenCvInput');
    const triggerCv = document.getElementById('btnTriggerCvInput');
    if (triggerCv && fileInp) triggerCv.onclick = () => fileInp.click();

    const s1Next = document.getElementById('btnSlide1Next');
    if (s1Next) s1Next.onclick = () => goSlide(2);
    const bTogSt = document.getElementById('btnToggleStories');
    if (bTogSt) bTogSt.onclick = () => { state.storiesOpen = !state.storiesOpen; render(); };
    const bSaveSt = document.getElementById('btnSaveStory');
    if (bSaveSt) bSaveSt.onclick = saveStoriesFromSlide1;

    const cMap = document.getElementById('cardGoMap');
    if (cMap) cMap.onclick = () => { state.filterNewOnly = false; state.browseMode = 'map'; goSlide(3); };
    const fMap = document.getElementById('btnFooterMap');
    if (fMap) fMap.onclick = () => { state.filterNewOnly = false; state.browseMode = 'map'; goSlide(3); };
    const cList = document.getElementById('cardGoList');
    if (cList) cList.onclick = () => { state.filterNewOnly = false; state.browseMode = 'list'; goSlide(3); };
    const cNew = document.getElementById('cardGoNewOffers');
    if (cNew) {
      cNew.onclick = () => {
        state.filterNewOnly = true;
        state.filterSpain = false;
        state.filterRemote = false;
        state.browseMode = 'list';
        goSlide(3);
      };
    }
    const bUrl = document.getElementById('btnInspectUrl');
    if (bUrl) bUrl.onclick = () => inspectLinkedInInput(document.getElementById('linkedinUrlInput').value);
    const bHm = document.getElementById('btnGoHiddenMarket');
    if (bHm) bHm.onclick = () => goSlide(8);

    const bCalcMkt = document.getElementById('btnCalcMarket');
    if (bCalcMkt) bCalcMkt.onclick = loadMarketReality;
    const cRem = document.getElementById('chipCalcRemote');
    if (cRem) cRem.onclick = () => { state.marketCalcRemote = !state.marketCalcRemote; render(); };
    const cSpa = document.getElementById('chipCalcSpain');
    if (cSpa) cSpa.onclick = () => { state.marketCalcSpain = !state.marketCalcSpain; render(); };
    const cS45 = document.getElementById('chipCalcSal45');
    if (cS45) cS45.onclick = () => { state.marketCalcMinSal = state.marketCalcMinSal >= 45000 ? 0 : 45000; render(); };

    // Slide 3
    const searchInp = document.getElementById('offerSearchInput');
    if (searchInp) {
      const commitSearch = (rawVal) => {
        const parsed = parseNaturalSearch(rawVal);
        searchInp.dataset.submittedVal = parsed.cleanedQuery;
        state.searchQuery = parsed.cleanedQuery;
        if (parsed.changedFilter) syncSlide3FilterChips();
        setTimeout(() => {
          if (state.browseMode === 'map') loadMapOffers();
          else loadListOffers();
        }, 0);
      };
      searchInp.onkeydown = (ev) => {
        if (ev.key === 'Enter') {
          ev.preventDefault();
          commitSearch(searchInp.value);
        }
      };
      searchInp.onchange = () => {
        const val = searchInp.value;
        if (searchInp.dataset.submittedVal === val && state.searchQuery === val) return;
        commitSearch(val);
      };
    }
    const bVoiceSearch = document.getElementById('btnVoiceSearch');
    if (bVoiceSearch) bVoiceSearch.onclick = dictateSearchQuery;
    const togMode = document.getElementById('btnToggleBrowseMode');
    if (togMode) {
      togMode.onclick = () => {
        state.browseMode = state.browseMode === 'map' ? 'list' : 'map';
        if (state.browseMode === 'list') loadListOffers();
        else { render(); loadMapOffers(); }
      };
    }
    document.querySelectorAll('[data-filter]').forEach(btn => {
      btn.onclick = () => {
        const f = btn.getAttribute('data-filter');
        if (f === 'all') {
          state.filterSpain = false;
          state.filterRemote = false;
          state.filterNewOnly = false;
          state.filterNew24h = false;
          state.filterTriage = '';
          state.filterOppType = '';
        } else if (f === 'es') {
          state.filterSpain = !state.filterSpain;
        } else if (f === 'remote') {
          state.filterRemote = !state.filterRemote;
        } else if (f === 'new3d') {
          state.filterNewOnly = !state.filterNewOnly;
        } else if (f === 'new24h') {
          state.filterNew24h = !state.filterNew24h;
        } else if (f === 'match' || f === 'needs_review' || f === 'mismatch') {
          state.filterTriage = (state.filterTriage === f) ? '' : f;
          if (state.browseMode === 'map') state.browseMode = 'list';
        } else if (f === 'direct_role' || f === 'freelance_gig') {
          state.filterOppType = (state.filterOppType === f) ? '' : f;
          if (state.browseMode === 'map') state.browseMode = 'list';
        }
        syncSlide3FilterChips();
        if (state.browseMode === 'map') loadMapOffers();
        else loadListOffers();
      };
    });
    const bNoise = document.getElementById('btnToggleNoise');
    if (bNoise) {
      bNoise.onclick = () => {
        state.hideNoise = !state.hideNoise;
        syncSlide3FilterChips();
        if (state.browseMode === 'map') loadMapOffers();
        else loadListOffers();
      };
    }
    const flRemote = document.getElementById('btnFloatingRemote');
    if (flRemote) flRemote.onclick = () => openZoneSheet({ city: 'Remoto', remoteOnly: true, count: state.remoteCount });
    const retryMap = document.getElementById('btnRetryMapPill');
    if (retryMap) retryMap.onclick = () => { retryMap.style.display = 'none'; loadMapOffers(); };
    const topZone = document.getElementById('btnOpenTopZone');
    if (topZone) {
      topZone.onclick = () => {
        const first = state.mapClusters && state.mapClusters[0];
        if (first) openZoneSheet({ hubId: first.id, city: first.city, count: first.count });
        else openZoneSheet({ city: 'Mejores ofertas', remoteOnly: false, count: state.mapTotalOffers });
      };
    }
    const clrList = document.getElementById('btnClearListFilter');
    if (clrList) clrList.onclick = () => { state.searchQuery = ''; state.filterSpain = false; state.filterRemote = false; state.filterNewOnly = false; loadListOffers(); };
    const bSavePreset = document.getElementById('btnSaveSearchPreset');
    if (bSavePreset) bSavePreset.onclick = saveCurrentSearchPreset;
    document.querySelectorAll('[data-preset-id]').forEach(btn => {
      btn.onclick = () => {
        const sid = btn.getAttribute('data-preset-id');
        const entry = state.savedSearches.find(s => s.id === sid);
        if (entry) applySavedSearchPreset(entry);
      };
    });
    document.querySelectorAll('[data-del-preset-id]').forEach(btn => {
      btn.onclick = (ev) => {
        ev.stopPropagation();
        deleteSavedSearchPreset(btn.getAttribute('data-del-preset-id'));
      };
    });
    const bResetDis = document.getElementById('btnResetDismissed');
    if (bResetDis) bResetDis.onclick = resetDismissedOffers;
    const bRestoreChip = document.getElementById('btnRestoreDismissedChip');
    if (bRestoreChip) bRestoreChip.onclick = resetDismissedOffers;
    const bShowMore = document.getElementById('btnShowMoreList');
    if (bShowMore) {
      bShowMore.onclick = () => {
        const visibleCount = getVisibleListOffers().length;
        if (state.listVisibleCount + 25 <= visibleCount) {
          state.listVisibleCount += 25;
          render();
        } else if (state.listOffset < state.listTotalFiltered && !state.listLoadingMore) {
          state.listVisibleCount += 25;
          loadListOffers(true);
        } else if (visibleCount > state.listVisibleCount) {
          state.listVisibleCount = visibleCount;
          render();
        }
      };
    }
    const bLoadMoreEmpty = document.getElementById('btnLoadMoreListEmpty');
    if (bLoadMoreEmpty) {
      bLoadMoreEmpty.onclick = () => {
        if (!state.listLoadingMore) {
          state.listVisibleCount += 25;
          loadListOffers(true);
        }
      };
    }
    const bMapFoot = document.getElementById('btnSwitchToMapFooter');
    if (bMapFoot) bMapFoot.onclick = () => { state.browseMode = 'map'; render(); loadMapOffers(); };

    const visibleList = getVisibleListOffers().slice(0, state.listVisibleCount);
    const animateAndCommit = (idx, dir) => {
      const off = visibleList[idx];
      if (!off) return;
      const fg = document.querySelector(`[data-list-card="${idx}"]`);
      const bg = document.querySelector(`[data-swipe-bg="${idx}"]`);
      if (bg) bg.setAttribute('data-swipe-dir', dir);
      if (fg) {
        fg.classList.remove('is-dragging');
        fg.style.transform = dir === 'right' ? 'translateX(115%) rotate(4deg)' : 'translateX(-115%) rotate(-4deg)';
        fg.style.opacity = '0';
      }
      setTimeout(() => {
        if (dir === 'right') toggleFavoriteOffer(off);
        else dismissOffer(off);
      }, 170);
    };

    document.querySelectorAll('[data-inspect-idx]').forEach(btn => {
      btn.onclick = (ev) => {
        ev.stopPropagation();
        const idx = Number(btn.getAttribute('data-inspect-idx'));
        const off = visibleList[idx];
        if (off) selectOfferAndInspect(off, visibleList, idx);
      };
    });
    document.querySelectorAll('[data-swipe-right-idx]').forEach(btn => {
      btn.onclick = (ev) => {
        ev.stopPropagation();
        animateAndCommit(Number(btn.getAttribute('data-swipe-right-idx')), 'right');
      };
    });
    document.querySelectorAll('[data-swipe-left-idx]').forEach(btn => {
      btn.onclick = (ev) => {
        ev.stopPropagation();
        animateAndCommit(Number(btn.getAttribute('data-swipe-left-idx')), 'left');
      };
    });
    document.querySelectorAll('[data-list-card]').forEach(card => {
      const idx = Number(card.getAttribute('data-list-card'));
      const bg = document.querySelector(`[data-swipe-bg="${idx}"]`);
      let startX = 0;
      let startY = 0;
      let dx = 0;
      let dragging = false;
      let pointerDown = false;
      let blockDrag = false;

      card.addEventListener('pointerdown', (ev) => {
        if (ev.target && ev.target.closest('button, a')) {
          blockDrag = true;
          return;
        }
        blockDrag = false;
        pointerDown = true;
        dragging = false;
        dx = 0;
        startX = ev.clientX;
        startY = ev.clientY;
      });
      card.addEventListener('pointermove', (ev) => {
        if (!pointerDown || blockDrag) return;
        const curDx = ev.clientX - startX;
        const curDy = ev.clientY - startY;
        if (!dragging) {
          if (Math.abs(curDx) > 12 && Math.abs(curDx) > Math.abs(curDy) * 1.2) {
            dragging = true;
            card.classList.add('is-dragging');
            try { card.setPointerCapture(ev.pointerId); } catch (_) {}
          } else if (Math.abs(curDy) > 16) {
            pointerDown = false;
            return;
          } else {
            return;
          }
        }
        dx = curDx;
        const rot = Math.max(-6, Math.min(6, dx * 0.025));
        card.style.transform = `translateX(${dx}px) rotate(${rot}deg)`;
        if (bg) bg.setAttribute('data-swipe-dir', dx >= 0 ? 'right' : 'left');
      });
      const finishSwipe = () => {
        if (!pointerDown) return;
        pointerDown = false;
        if (!dragging) return;
        card.classList.remove('is-dragging');
        if (dx > 85) {
          animateAndCommit(idx, 'right');
        } else if (dx < -85) {
          animateAndCommit(idx, 'left');
        } else {
          card.style.transform = '';
          if (bg) bg.removeAttribute('data-swipe-dir');
        }
        setTimeout(() => { dragging = false; }, 60);
      };
      card.addEventListener('pointerup', finishSwipe);
      card.addEventListener('pointercancel', finishSwipe);
      card.addEventListener('click', (ev) => {
        if (dragging || Math.abs(dx) > 12 || (ev.target && ev.target.closest('button, a'))) return;
        const off = visibleList[idx];
        if (off) selectOfferAndInspect(off, visibleList, idx);
      });
    });

    // Slide 4
    const bInsPrev = document.getElementById('btnInspectPrev');
    if (bInsPrev) {
      bInsPrev.onclick = () => {
        if (state.inspectIndex > 0) {
          const nextIdx = state.inspectIndex - 1;
          selectOfferAndInspect(state.inspectQueue[nextIdx], state.inspectQueue, nextIdx);
        }
      };
    }
    const bInsNext = document.getElementById('btnInspectNext');
    if (bInsNext) {
      bInsNext.onclick = () => {
        if (state.inspectIndex >= 0 && state.inspectIndex + 1 < state.inspectQueue.length) {
          const nextIdx = state.inspectIndex + 1;
          selectOfferAndInspect(state.inspectQueue[nextIdx], state.inspectQueue, nextIdx);
        }
      };
    }
    const bFav4 = document.getElementById('btnToggleFavSlide4');
    if (bFav4 && state.selectedOffer) bFav4.onclick = () => toggleFavoriteOffer(state.selectedOffer);
    const bRecalc = document.getElementById('btnRecalcFit');
    if (bRecalc && state.selectedOffer && state.selectedOffer.key) {
      bRecalc.onclick = async () => {
        bRecalc.disabled = true;
        try {
          const desc = await api('/api/offers/describe?key=' + encodeURIComponent(state.selectedOffer.key) + '&force=1');
          if (desc && desc.ok) {
            state.describeData = desc;
            if (desc.offer) state.selectedOffer = Object.assign({}, state.selectedOffer, desc.offer);
            showToast('Encaje recalculado con tu perfil actual');
          }
        } catch (e) {
          showToast('Error recalculando encaje: ' + e.message);
        } finally {
          render();
        }
      };
    }
    const bDiscardClosed = document.getElementById('btnDiscardClosedOffer');
    if (bDiscardClosed && state.selectedOffer) {
      bDiscardClosed.onclick = () => {
        dismissOffer(state.selectedOffer);
        goSlide(3);
      };
    }
    const bFullDesc = document.getElementById('btnToggleFullDesc');
    if (bFullDesc) {
      bFullDesc.onclick = () => {
        state.descExpanded = !state.descExpanded;
        render();
      };
    }
    document.querySelectorAll('[data-gap]').forEach(btn => {
      btn.onclick = () => {
        const g = btn.getAttribute('data-gap');
        if (state.confirmedSkills.has(g)) state.confirmedSkills.delete(g);
        else state.confirmedSkills.add(g);
        render();
      };
    });
    const bCv = document.getElementById('btnBuildCv');
    if (bCv) {
      bCv.onclick = () => {
        state.tailorResult = null;
        goSlide(5);
      };
    }

    // Slide 5
    const bRetry = document.getElementById('btnRetryTailor');
    if (bRetry) bRetry.onclick = () => runTailorForSelectedOffer(false);
    const bFb = document.getElementById('btnFallbackRender');
    if (bFb) bFb.onclick = () => runTailorForSelectedOffer(true);
    const bSkipApply = document.getElementById('btnSkipToApply');
    if (bSkipApply) bSkipApply.onclick = () => goSlide(6);
    const bGoApply = document.getElementById('btnGoApply');
    if (bGoApply) bGoApply.onclick = () => goSlide(6);
    document.querySelectorAll('[data-tpl]').forEach(btn => {
      btn.onclick = () => switchTemplateAndRender(btn.getAttribute('data-tpl'));
    });
    const bMask = document.getElementById('btnToggleMaskContact');
    if (bMask) {
      bMask.onclick = () => {
        state.maskContact = !state.maskContact;
        switchTemplateAndRender(state.templateId);
      };
    }
    const bUndo = document.getElementById('btnUndoCv');
    if (bUndo) bUndo.onclick = undoTailoredCv;

    // Slide 6
    document.querySelectorAll('[data-pitch-tone]').forEach(btn => {
      btn.onclick = () => loadProofOfWorkPitch(false, btn.getAttribute('data-pitch-tone'));
    });
    const bPitch = document.getElementById('btnGenCopyPitch');
    if (bPitch) bPitch.onclick = () => loadProofOfWorkPitch(true);
    const bResDm = document.getElementById('btnResolveDm');
    if (bResDm) bResDm.onclick = resolveOfferDecisionMaker;
    const pFirstInp = document.getElementById('permFirstInput');
    if (pFirstInp) pFirstInp.oninput = () => { state.permFirst = pFirstInp.value; };
    const pLastInp = document.getElementById('permLastInput');
    if (pLastInp) pLastInp.oninput = () => { state.permLast = pLastInp.value; };
    const pDomInp = document.getElementById('permDomainInput');
    if (pDomInp) pDomInp.oninput = () => { state.permDomain = pDomInp.value; };
    const bPerm = document.getElementById('btnPermutateEmail');
    if (bPerm) bPerm.onclick = permutateDecisionMakerEmail;
    document.querySelectorAll('[data-perm-copy]').forEach(btn => {
      btn.onclick = () => {
        const cand = state.permResults[Number(btn.getAttribute('data-perm-copy'))];
        if (cand && cand.email) copyTextClipboard(cand.email, 'Email copiado');
      };
    });
    const bLoadFu = document.getElementById('btnLoadFollowups');
    if (bLoadFu) bLoadFu.onclick = () => loadOfferFollowups('');
    document.querySelectorAll('[data-fu-copy]').forEach(btn => {
      btn.onclick = () => {
        const fu = state.followupsList[Number(btn.getAttribute('data-fu-copy'))];
        if (fu && fu.body) copyTextClipboard(fu.body, 'Seguimiento copiado');
      };
    });
    const bApplied = document.getElementById('btnConfirmApplied');
    if (bApplied) bApplied.onclick = markApplicationSentAndPrepareInterview;

    // Slide 7
    document.querySelectorAll('[data-iv-mode]').forEach(btn => {
      btn.onclick = () => loadInterviewQuestionsForMode(btn.getAttribute('data-iv-mode'));
    });
    document.querySelectorAll('[data-fc-opt]').forEach(btn => {
      btn.onclick = () => answerFlashcard(Number(btn.getAttribute('data-fc-opt')));
    });
    const bNextFc = document.getElementById('btnNextFlashcard');
    if (bNextFc) {
      bNextFc.onclick = () => {
        state.flashIdx = (state.flashIdx + 1) % Math.max(1, (state.flashcards || []).length);
        state.flashChoice = null;
        render();
      };
    }
    const bRelFc = document.getElementById('btnReloadFlashcards');
    if (bRelFc) bRelFc.onclick = loadDueFlashcards;
    const sdInp = document.getElementById('sdSearchInput');
    if (sdInp) {
      sdInp.onkeydown = (ev) => { if (ev.key === 'Enter') loadSystemDesignCards(sdInp.value); };
    }
    const bSd = document.getElementById('btnSearchSd');
    if (bSd) bSd.onclick = () => loadSystemDesignCards(sdInp ? sdInp.value : state.sdQuery);
    const lcInp = document.getElementById('lcCompanyInput');
    if (lcInp) {
      lcInp.onkeydown = (ev) => { if (ev.key === 'Enter') loadCompanyCoding(lcInp.value); };
    }
    const bLc = document.getElementById('btnSearchLc');
    if (bLc) bLc.onclick = () => loadCompanyCoding(lcInp ? lcInp.value : state.lcCompany);
    document.querySelectorAll('[data-sd-speak]').forEach(btn => {
      btn.onclick = () => {
        const c = (state.sdCards || [])[Number(btn.getAttribute('data-sd-speak'))];
        if (!c) return;
        const es = c.es || {};
        const msg = `${c.title}. Arquitectura: ${(es.components || c.components || []).slice(0, 2).join('. ')}. Trade-off: ${(es.tradeoffs || c.tradeoffs || []).slice(0, 1).join('')}`;
        speakTextAsync(msg);
      };
    });
    const bWalk = document.getElementById('btnToggleWalkVoice');
    if (bWalk) bWalk.onclick = startWalkVoiceMode;
    const bSpeakQ = document.getElementById('btnSpeakCurrentQ');
    if (bSpeakQ) {
      bSpeakQ.onclick = () => {
        const q = (state.interviewQuestions || [])[state.interviewIdx % Math.max(1, (state.interviewQuestions || []).length)];
        if (q && q.question) speakTextAsync(q.question);
      };
    }
    const bPrevQ = document.getElementById('btnPrevQ');
    if (bPrevQ && state.interviewQuestions.length) {
      bPrevQ.onclick = () => {
        state.interviewIdx = (state.interviewIdx - 1 + state.interviewQuestions.length) % state.interviewQuestions.length;
        state.interviewEval = null;
        render();
      };
    }
    const bNextQ = document.getElementById('btnNextQ');
    if (bNextQ && state.interviewQuestions.length) {
      bNextQ.onclick = () => {
        state.interviewIdx = (state.interviewIdx + 1) % state.interviewQuestions.length;
        state.interviewEval = null;
        render();
      };
    }
    const ansBox = document.getElementById('interviewAnswerBox');
    if (ansBox) ansBox.oninput = () => { state.interviewAnswer = ansBox.value; };
    const bEval = document.getElementById('btnEvalAnswer');
    if (bEval) bEval.onclick = evaluateInterviewAnswer;
    const bMic = document.getElementById('btnDictateVoice');
    if (bMic) bMic.onclick = dictateVoice;
    const bIcs = document.getElementById('btnDownloadInterviewIcs');
    if (bIcs) bIcs.onclick = downloadInterviewIcs;
    const bNeg = document.getElementById('btnLoadNegotiation');
    if (bNeg) bNeg.onclick = loadNegotiationPlaybook;
    const bHome = document.getElementById('btnBackToHome');
    if (bHome) bHome.onclick = () => goSlide(2);

    // Slide 8 (Mercado oculto, Startups YC & CRM)
    document.querySelectorAll('[data-hm-tab]').forEach(btn => {
      btn.onclick = () => {
        const nextTab = btn.getAttribute('data-hm-tab') || 'yc';
        state.hmTab = nextTab;
        if (nextTab === 'yc' && !state.ycCompanies.length && !state.ycLoading) loadYcCompanies(false);
        else if (nextTab === 'crm') loadCrmCampaigns();
        else render();
      };
    });
    const ycSearch = document.getElementById('ycSearchInput');
    if (ycSearch) {
      ycSearch.onkeydown = (ev) => {
        if (ev.key === 'Enter') {
          ev.preventDefault();
          state.ycQuery = ycSearch.value.trim();
          loadYcCompanies(false);
        }
      };
      ycSearch.onchange = () => {
        if (state.ycQuery !== ycSearch.value.trim()) {
          state.ycQuery = ycSearch.value.trim();
          loadYcCompanies(false);
        }
      };
    }
    const bYcSync = document.getElementById('btnYcSyncNow');
    if (bYcSync) bYcSync.onclick = syncYcDirectoryNow;
    const bYcEu = document.getElementById('btnYcChipEu');
    if (bYcEu) bYcEu.onclick = () => { state.ycEuRemote = !state.ycEuRemote; loadYcCompanies(false); };
    const bYcHiring = document.getElementById('btnYcChipHiring');
    if (bYcHiring) bYcHiring.onclick = () => { state.ycHiringOnly = !state.ycHiringOnly; loadYcCompanies(false); };
    const bYcEmail = document.getElementById('btnYcChipEmail');
    if (bYcEmail) bYcEmail.onclick = () => { state.ycHasEmailOnly = !state.ycHasEmailOnly; loadYcCompanies(false); };
    const ycBatSel = document.getElementById('ycBatchSelect');
    if (ycBatSel) ycBatSel.onchange = () => { state.ycBatch = ycBatSel.value; loadYcCompanies(false); };
    const ycIndSel = document.getElementById('ycIndustrySelect');
    if (ycIndSel) ycIndSel.onchange = () => { state.ycIndustry = ycIndSel.value; loadYcCompanies(false); };
    document.querySelectorAll('[data-yc-discover]').forEach(btn => {
      btn.onclick = () => {
        const idx = Number(btn.getAttribute('data-yc-discover'));
        const comp = state.ycCompanies[idx];
        if (comp) discoverYcContact(comp);
      };
    });
    document.querySelectorAll('[data-yc-copy]').forEach(btn => {
      btn.onclick = () => {
        const parts = String(btn.getAttribute('data-yc-copy') || '').split(':');
        const comp = state.ycCompanies[Number(parts[0])];
        const em = comp && comp.contact_intel && comp.contact_intel.emails && comp.contact_intel.emails[Number(parts[1])];
        if (em && em.address) copyTextClipboard(em.address, 'Email copiado');
      };
    });
    document.querySelectorAll('[data-yc-crm]').forEach(btn => {
      btn.onclick = () => {
        const parts = String(btn.getAttribute('data-yc-crm') || '').split(':');
        const comp = state.ycCompanies[Number(parts[0])];
        const eidx = Number(parts[1]);
        const em = (eidx >= 0 && comp && comp.contact_intel && comp.contact_intel.emails) ? comp.contact_intel.emails[eidx] : null;
        if (comp) addYcToOutreachCrm(comp, em ? em.address : '');
      };
    });
    document.querySelectorAll('[data-yc-add-ats]').forEach(btn => {
      btn.onclick = () => {
        const comp = state.ycCompanies[Number(btn.getAttribute('data-yc-add-ats'))];
        if (comp) addYcAtsPortal(comp);
      };
    });
    const bYcMore = document.getElementById('btnYcLoadMore');
    if (bYcMore) bYcMore.onclick = () => loadYcCompanies(true);

    const hmR = document.getElementById('hmRoleInput');
    if (hmR) hmR.oninput = () => { state.hmRole = hmR.value; };
    const hmC = document.getElementById('hmCityInput');
    if (hmC) hmC.oninput = () => { state.hmCity = hmC.value; };
    const bHmP = document.getElementById('btnHmPreview');
    if (bHmP) bHmP.onclick = previewHiddenMarket;
    const bHmD = document.getElementById('btnHmCreateDrafts');
    if (bHmD) bHmD.onclick = createHiddenMarketDrafts;
    const bOpenCrm = document.getElementById('btnOpenCreatedInCrm');
    if (bOpenCrm && state.hmCampaign) {
      bOpenCrm.onclick = () => {
        state.hmTab = 'crm';
        state.crmSelectedSlug = state.hmCampaign.slug;
        loadCrmCampaigns(state.hmCampaign.slug);
      };
    }

    const crmSel = document.getElementById('crmCampaignSelect');
    if (crmSel) crmSel.onchange = () => loadCrmCampaigns(crmSel.value);
    document.querySelectorAll('[data-crm-filter]').forEach(btn => {
      btn.onclick = () => {
        state.crmStatusFilter = btn.getAttribute('data-crm-filter') || 'all';
        render();
      };
    });
    document.querySelectorAll('[data-crm-status]').forEach(sel => {
      sel.onchange = () => {
        const cid = sel.getAttribute('data-crm-status');
        if (state.crmActiveCampaign && cid) updateCrmItemStatus(state.crmActiveCampaign.slug, cid, sel.value);
      };
    });

    const bBack2 = document.getElementById('btnBackSlide2');
    if (bBack2) bBack2.onclick = () => goSlide(2);
  }

  // --- Share Intent Android & Gestos táctiles ---
  function initShareListeners() {
    const params = new URLSearchParams(window.location.search);
    const shared = params.get('url') || params.get('text') || params.get('shared');
    if (shared) inspectLinkedInInput(shared);

    window.addEventListener('autojob:share', (e) => {
      if (e && e.detail) inspectLinkedInInput(e.detail.url || e.detail.text || e.detail);
    });

    if (window.Capacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.App) {
      window.Capacitor.Plugins.App.addListener('appUrlOpen', (data) => {
        try {
          const u = new URL(data.url);
          inspectLinkedInInput(u.searchParams.get('url') || u.searchParams.get('text') || data.url);
        } catch (_) {
          if (data && data.url) inspectLinkedInInput(data.url);
        }
      });
      window.Capacitor.Plugins.App.addListener('backButton', prevSlide);
    }
  }

  function initGlobalShellControls() {
    document.getElementById('backBtn').innerHTML = I.svg('arrowLeft', '', 20);
    updateTopbarFavBtn();
    document.getElementById('themeBtn').innerHTML = I.svg('sunMoon', '', 20);
    document.getElementById('settingsBtn').innerHTML = I.svg('settings', '', 20);
    document.getElementById('closeSheetBtn').innerHTML = I.svg('x', '', 18);
    document.getElementById('closeDrawerBtn').innerHTML = I.svg('x', '', 18);

    document.getElementById('backBtn').onclick = prevSlide;
    const favTopBtn = document.getElementById('favoritesBtn');
    if (favTopBtn) favTopBtn.onclick = openFavoritesSheet;
    document.getElementById('themeBtn').onclick = () => {
      const cur = document.documentElement.getAttribute('data-theme') || 'light';
      const next = cur === 'light' ? 'dark' : 'light';
      document.documentElement.setAttribute('data-theme', next);
      localStorage.setItem('autojob_theme', next);
    };
    document.getElementById('settingsBtn').onclick = openSettingsDrawer;
    document.getElementById('closeDrawerBtn').onclick = closeSettingsDrawer;
    document.getElementById('settingsOverlay').onclick = (e) => {
      if (e.target && e.target.id === 'settingsOverlay') closeSettingsDrawer();
    };
    document.getElementById('closeSheetBtn').onclick = closeBottomSheet;
    document.getElementById('hiddenCvInput').onchange = (e) => {
      const f = e.target && e.target.files && e.target.files[0];
      if (f) uploadPdfFile(f);
      e.target.value = '';
    };

    // Swipe horizontal suave entre diapositivas (desactivado dentro del mapa o inputs)
    const stage = document.getElementById('slideStage');
    let sx = 0;
    let sy = 0;
    let swipeBlocked = false;
    stage.addEventListener('touchstart', (ev) => {
      const t = ev.touches && ev.touches[0];
      if (!t) return;
      sx = t.clientX;
      sy = t.clientY;
      swipeBlocked = Boolean(ev.target && ev.target.closest('.leaflet-container, [data-no-swipe], input, textarea, select, .bottom-sheet'));
    }, { passive: true });
    stage.addEventListener('touchend', (ev) => {
      if (swipeBlocked) return;
      const t = ev.changedTouches && ev.changedTouches[0];
      if (!t) return;
      const dx = t.clientX - sx;
      const dy = t.clientY - sy;
      if (Math.abs(dx) > 76 && Math.abs(dx) > Math.abs(dy) * 1.9) {
        if (dx > 0 && state.slide > 1) {
          prevSlide();
        } else if (dx < 0) {
          if (state.slide === 1 && state.hasProfile) goSlide(2);
          else if (state.slide === 2) { state.browseMode = 'map'; goSlide(3); }
          else if (state.slide >= 4 && state.slide < 7 && state.selectedOffer) goSlide(state.slide + 1);
        }
      }
    }, { passive: true });
  }

  initGlobalShellControls();
  bootstrap();
})();
