/**
 * journey-machine.js — Explicit On-Rails Journey State Machine for AutoJob (UMD).
 * Models guided multi-tab flows inspired by Jobzen Candiboost + Easont appMachine.ts:
 *   1. offer_from_map   (Mapa -> Match & Gaps -> Estudio CV -> Envío -> STAR -> Tracker)
 *   2. offer_from_list  (Lista -> Match & Gaps -> Estudio CV -> Envío -> STAR -> Tracker)
 *   3. hidden_market    (Targeting -> Exclusiones -> Borradores .eml -> STAR -> Tracker)
 *   4. linkedin_share   (Inspección URL -> Match & Gaps -> Estudio CV -> Envío -> STAR -> Tracker)
 *   5. onboarding       (Servidor/Tailscale -> Subir CV PDF -> Auditoría 27-Checks)
 */
(function(root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.AutoJobJourney = factory();
  }
}(typeof self !== 'undefined' ? self : this, function() {
  const STORAGE_KEY = 'autojob_active_journey_v1';

  const FLOWS = {
    offer_from_map: {
      id: 'offer_from_map',
      title: 'Desde Mapa Interactivo',
      steps: [
        { id: 'pick_map', label: '1. Elegir en Mapa', shortLabel: 'Mapa', tab: 'offers', viewMode: 'map', hint: 'Explora ciudades o hubs remotos y selecciona una oferta.' },
        { id: 'keyword_gap', label: '2. Match y Gaps', shortLabel: 'Gaps', tab: 'rail-gap', hint: 'Marca solo las skills reales que dominas antes de adaptar el CV.' },
        { id: 'cv_studio', label: '3. Estudio CV', shortLabel: 'CV ATS', tab: 'studio', hint: 'Elige plantilla Typst, mejora bullets con Ollama y compila PDF.' },
        { id: 'apply_prep', label: '4. Formulario y Envío', shortLabel: 'Envío', tab: 'rail-apply', hint: 'Revisa preguntas ATS, descarga tu PDF y abre la oferta para enviar.' },
        { id: 'interview_star', label: '5. Entrevista STAR', shortLabel: 'STAR', tab: 'interview', hint: 'Practica las 6 preguntas de esta vacante y mide tu Redo-Gain.' },
        { id: 'track_done', label: '6. Seguimiento', shortLabel: 'Tracker', tab: 'tracker', hint: 'Registra la candidatura y programa tu follow-up.' },
      ],
    },
    offer_from_list: {
      id: 'offer_from_list',
      title: 'Desde Lista de Ofertas',
      steps: [
        { id: 'pick_list', label: '1. Elegir en Lista', shortLabel: 'Lista', tab: 'offers', viewMode: 'list', hint: 'Filtra por match, jurisdicción o ATS directo y pulsa Iniciar viaje.' },
        { id: 'keyword_gap', label: '2. Match y Gaps', shortLabel: 'Gaps', tab: 'rail-gap', hint: 'Marca solo las skills reales que dominas antes de adaptar el CV.' },
        { id: 'cv_studio', label: '3. Estudio CV', shortLabel: 'CV ATS', tab: 'studio', hint: 'Elige plantilla Typst, mejora bullets con Ollama y compila PDF.' },
        { id: 'apply_prep', label: '4. Formulario y Envío', shortLabel: 'Envío', tab: 'rail-apply', hint: 'Revisa preguntas ATS, descarga tu PDF y abre la oferta para enviar.' },
        { id: 'interview_star', label: '5. Entrevista STAR', shortLabel: 'STAR', tab: 'interview', hint: 'Practica las 6 preguntas de esta vacante y mide tu Redo-Gain.' },
        { id: 'track_done', label: '6. Seguimiento', shortLabel: 'Tracker', tab: 'tracker', hint: 'Registra la candidatura y programa tu follow-up.' },
      ],
    },
    hidden_market: {
      id: 'hidden_market',
      title: 'Mercado Oculto (Espontáneas)',
      steps: [
        { id: 'sp_target', label: '1. Ciudad y Radio', shortLabel: 'Radio', tab: 'spontaneous', hint: 'Define puesto objetivo, alias y radio Haversine en España.' },
        { id: 'sp_exclusions', label: '2. Exclusiones', shortLabel: 'Seguridad', tab: 'spontaneous', hint: 'Revisa empleadores bloqueados, empresas ya contactadas y sectores.' },
        { id: 'sp_outreach', label: '3. Borradores .eml', shortLabel: 'Mensajes', tab: 'spontaneous', hint: 'Personaliza plantilla, revisa muestras y descarga cada .eml.' },
        { id: 'interview_star', label: '4. Práctica STAR', shortLabel: 'STAR', tab: 'interview', hint: 'Prepara tu pitch para la empresa que haya respondido.' },
        { id: 'track_done', label: '5. Postulaciones', shortLabel: 'Tracker', tab: 'tracker', hint: 'Confirma los contactos enviados manualmente en el Tracker.' },
      ],
    },
    linkedin_share: {
      id: 'linkedin_share',
      title: 'Enlace LinkedIn',
      steps: [
        { id: 'linkedin_inspect', label: '1. Leer URL LinkedIn', shortLabel: 'LinkedIn', tab: 'jobs', hint: 'Pega o comparte el enlace de la vacante para analizarla en local.' },
        { id: 'keyword_gap', label: '2. Match y Gaps', shortLabel: 'Gaps', tab: 'rail-gap', hint: 'Control anti-alucinación sobre skills de la oferta.' },
        { id: 'cv_studio', label: '3. Estudio CV', shortLabel: 'CV ATS', tab: 'studio', hint: 'Adapta y compila el CV Typst con score 27-checks.' },
        { id: 'apply_prep', label: '4. Envío Manual', shortLabel: 'Envío', tab: 'rail-apply', hint: 'Abre la vacante con tu PDF adaptado listo.' },
        { id: 'interview_star', label: '5. Entrevista STAR', shortLabel: 'STAR', tab: 'interview', hint: 'Genera 6 preguntas específicas para esa vacante.' },
        { id: 'track_done', label: '6. Seguimiento', shortLabel: 'Tracker', tab: 'tracker', hint: 'Guarda el estado y follow-up en tu Tracker.' },
      ],
    },
    onboarding: {
      id: 'onboarding',
      title: 'Configuración Inicial',
      steps: [
        { id: 'connect_server', label: '1. Conectar Servidor', shortLabel: 'Servidor', tab: 'connection', hint: 'Verifica conexión local o Tailscale HTTPS con tu PC.' },
        { id: 'upload_cv', label: '2. Subir CV Base', shortLabel: 'Perfil', tab: 'profile', hint: 'Importa tu CV PDF para crear tu fuente de verdad sin inventos.' },
        { id: 'score_audit', label: '3. Auditoría 27-Checks', shortLabel: 'Auditoría', tab: 'studio', hint: 'Comprueba tu puntuación ATS inicial y plantillas.' },
      ],
    },
  };

  function _clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function createEngine(storageAdapter) {
    const store = storageAdapter || (typeof localStorage !== 'undefined' ? localStorage : null);
    let state = null;
    const listeners = new Set();

    function _load() {
      if (!store) return null;
      try {
        const raw = store.getItem(STORAGE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw);
        if (parsed && parsed.flowId && FLOWS[parsed.flowId]) {
          return parsed;
        }
      } catch (_) {}
      return null;
    }

    function _persist() {
      if (!store) return;
      try {
        if (state) store.setItem(STORAGE_KEY, JSON.stringify(state));
        else store.removeItem(STORAGE_KEY);
      } catch (_) {}
    }

    function _notify() {
      const snap = getState();
      listeners.forEach(fn => {
        try { fn(snap); } catch (_) {}
      });
    }

    state = _load();

    function getState() {
      if (!state) return null;
      const flow = FLOWS[state.flowId];
      if (!flow) return null;
      const idx = Math.max(0, Math.min(flow.steps.length - 1, Number(state.stepIndex || 0)));
      return {
        flowId: flow.id,
        title: flow.title,
        stepIndex: idx,
        totalSteps: flow.steps.length,
        step: _clone(flow.steps[idx]),
        steps: _clone(flow.steps),
        context: _clone(state.context || {}),
        canPrev: idx > 0,
        canNext: idx < flow.steps.length - 1,
        updatedAt: state.updatedAt || null,
      };
    }

    function startJourney(flowId, initialContext, startIndex) {
      const flow = FLOWS[flowId];
      if (!flow) throw new Error('Unknown journey flow: ' + flowId);
      const maxIdx = flow.steps.length - 1;
      const idx = Math.max(0, Math.min(maxIdx, Number(startIndex || 0)));
      state = {
        flowId: flow.id,
        stepIndex: idx,
        context: Object.assign({
          confirmedSkills: [],
          forbiddenSkills: [],
          templateId: 'modern',
        }, initialContext || {}),
        updatedAt: new Date().toISOString(),
      };
      _persist();
      _notify();
      return getState();
    }

    function goToStep(index) {
      if (!state || !FLOWS[state.flowId]) return null;
      const maxIdx = FLOWS[state.flowId].steps.length - 1;
      state.stepIndex = Math.max(0, Math.min(maxIdx, Number(index)));
      state.updatedAt = new Date().toISOString();
      _persist();
      _notify();
      return getState();
    }

    function nextStep() {
      if (!state || !FLOWS[state.flowId]) return null;
      const maxIdx = FLOWS[state.flowId].steps.length - 1;
      if (state.stepIndex < maxIdx) {
        state.stepIndex += 1;
        state.updatedAt = new Date().toISOString();
        _persist();
        _notify();
      }
      return getState();
    }

    function prevStep() {
      if (!state || !FLOWS[state.flowId]) return null;
      if (state.stepIndex > 0) {
        state.stepIndex -= 1;
        state.updatedAt = new Date().toISOString();
        _persist();
        _notify();
      }
      return getState();
    }

    function patchContext(partial) {
      if (!state) return null;
      state.context = Object.assign({}, state.context || {}, partial || {});
      state.updatedAt = new Date().toISOString();
      _persist();
      _notify();
      return getState();
    }

    function abandonJourney() {
      state = null;
      _persist();
      _notify();
      return null;
    }

    function subscribe(fn) {
      if (typeof fn === 'function') listeners.add(fn);
      return function unsubscribe() { listeners.delete(fn); };
    }

    return {
      FLOWS: FLOWS,
      STORAGE_KEY: STORAGE_KEY,
      getState: getState,
      startJourney: startJourney,
      goToStep: goToStep,
      nextStep: nextStep,
      prevStep: prevStep,
      patchContext: patchContext,
      abandonJourney: abandonJourney,
      subscribe: subscribe,
    };
  }

  return {
    FLOWS: FLOWS,
    STORAGE_KEY: STORAGE_KEY,
    createEngine: createEngine,
  };
}));
