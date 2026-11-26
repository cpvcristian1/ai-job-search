/**
 * easont-icons.js — Biblioteca de iconos vectoriales y ThinkingOrb (Easont)
 * Cero emojis: iconografía SVG geométrica limpia y coherente con Liquid Glass.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.EasontIcons = factory();
  }
}(typeof self !== 'undefined' ? self : this, function () {
  const ICONS = {
    arrowLeft: `<path d="M19 12H5"/><path d="m12 19-7-7 7-7"/>`,
    arrowRight: `<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>`,
    chevronRight: `<path d="m9 18 6-6-6-6"/>`,
    check: `<path d="M20 6 9 17l-5-5"/>`,
    x: `<path d="M18 6 6 18"/><path d="m6 6 12 12"/>`,
    sunMoon: `<circle cx="12" cy="12" r="4" fill="var(--accent-soft)"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>`,
    settings: `<circle cx="12" cy="12" r="3" fill="var(--accent-soft)"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 0 1 0 4h-.09c-.66 0-1.25.4-1.51 1Z"/>`,
    mapPin: `<path d="M20 10c0 5-8 11-8 11s-8-6-8-11a8 8 0 0 1 16 0Z" fill="var(--accent-soft)"/><circle cx="12" cy="10" r="3"/>`,
    compass: `<circle cx="12" cy="12" r="9" fill="var(--accent-soft)"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>`,
    sparkles: `<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z" fill="var(--accent-soft)"/><path d="M5 3v4"/><path d="M3 5h4"/><path d="M19 17v4"/><path d="M17 19h4"/>`,
    link: `<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>`,
    mail: `<rect width="20" height="16" x="2" y="4" rx="3" fill="var(--accent-soft)"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>`,
    fileText: `<path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2Z" fill="var(--accent-soft)"/><polyline points="14 2 14 8 20 8"/><line x1="16" x2="8" y1="13" y2="13"/><line x1="16" x2="8" y1="17" y2="17"/><line x1="10" x2="8" y1="9" y2="9"/>`,
    upload: `<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>`,
    shieldCheck: `<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" fill="var(--accent-soft)"/><path d="m9 12 2 2 4-4"/>`,
    list: `<line x1="8" x2="21" y1="6" y2="6"/><line x1="8" x2="21" y1="12" y2="12"/><line x1="8" x2="21" y1="18" y2="18"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>`,
    search: `<circle cx="11" cy="11" r="7" fill="var(--accent-soft)"/><path d="m21 21-4.35-4.35"/>`,
    download: `<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>`,
    externalLink: `<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" x2="21" y1="14" y2="3"/>`,
    mic: `<rect width="6" height="11" x="9" y="2" rx="3" fill="var(--accent-soft)"/><path d="M5 10v2a7 7 0 0 0 14 0v-2"/><line x1="12" x2="12" y1="19" y2="22"/>`,
    refresh: `<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/>`,
    briefcase: `<rect width="20" height="14" x="2" y="7" rx="2.5" fill="var(--accent-soft)"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>`,
    globe: `<circle cx="12" cy="12" r="9" fill="var(--accent-soft)"/><path d="M2.5 12h19"/><path d="M12 2.5a14.5 14.5 0 0 1 0 19 14.5 14.5 0 0 1 0-19"/>`,
    sliders: `<line x1="4" x2="4" y1="21" y2="14"/><line x1="4" x2="4" y1="10" y2="3"/><line x1="12" x2="12" y1="21" y2="12"/><line x1="12" x2="12" y1="8" y2="3"/><line x1="20" x2="20" y1="21" y2="16"/><line x1="20" x2="20" y1="12" y2="3"/><line x1="2" x2="6" y1="14" y2="14"/><line x1="10" x2="14" y1="8" y2="8"/><line x1="18" x2="22" y1="16" y2="16"/>`,
    cpu: `<rect width="14" height="14" x="5" y="5" rx="2" fill="var(--accent-soft)"/><path d="M9 1v4"/><path d="M15 1v4"/><path d="M9 19v4"/><path d="M15 19v4"/><path d="M1 9h4"/><path d="M1 15h4"/><path d="M19 9h4"/><path d="M19 15h4"/>`,
    layers: `<polygon points="12 2 2 7 12 12 22 7 12 2" fill="var(--accent-soft)"/><polyline points="2 12 12 17 22 12"/><polyline points="2 17 12 22 22 17"/>`,
    wifi: `<path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M1.42 9a16 16 0 0 1 21.16 0"/><path d="M8.53 16.11a6 6 0 0 1 6.95 0"/><circle cx="12" cy="20" r="1" fill="currentColor"/>`,
    heart: `<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>`,
    heartFilled: `<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z" fill="currentColor"/>`,
  };

  function svg(name, className, size) {
    const body = ICONS[name] || ICONS.sparkles;
    const s = size || 22;
    const cls = className ? ` class="easont-svg ${className}"` : ' class="easont-svg"';
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"${cls}>${body}</svg>`;
  }

  function thinkingOrb(mode, size) {
    const px = size || 88;
    const m = mode || 'composing';
    if (m === 'searching') {
      return `
        <svg viewBox="0 0 48 48" width="${px}" height="${px}" fill="var(--accent)" class="thinking-orb" aria-hidden="true">
          <g class="orb-spin">
            <circle cx="24" cy="8" r="2.1" opacity="0.95"/>
            <circle cx="36" cy="14" r="1.9" opacity="0.75"/>
            <circle cx="40" cy="24" r="2.1" opacity="0.9"/>
            <circle cx="35" cy="35" r="1.8" opacity="0.7"/>
            <circle cx="24" cy="40" r="2.0" opacity="0.85"/>
            <circle cx="12" cy="34" r="1.8" opacity="0.65"/>
            <circle cx="8" cy="24" r="2.1" opacity="0.9"/>
            <circle cx="13" cy="13" r="1.8" opacity="0.7"/>
          </g>
          <circle cx="24" cy="24" r="9" fill="none" stroke="var(--accent)" stroke-width="1.4" stroke-dasharray="4 3" class="orb-spin-rev" opacity="0.55"/>
          <circle cx="24" cy="24" r="3.6" class="orb-pulse"/>
        </svg>`;
    }
    return `
      <svg viewBox="0 0 48 48" width="${px}" height="${px}" fill="var(--accent)" class="thinking-orb" aria-hidden="true">
        <g class="orb-spin">
          <circle cx="24" cy="7" r="2.3" opacity="0.95"/>
          <circle cx="37" cy="14" r="2.0" opacity="0.75"/>
          <circle cx="40" cy="28" r="2.2" opacity="0.9"/>
          <circle cx="28" cy="40" r="1.9" opacity="0.7"/>
          <circle cx="12" cy="36" r="2.1" opacity="0.85"/>
          <circle cx="8" cy="18" r="1.8" opacity="0.65"/>
        </g>
        <g class="orb-spin-rev">
          <circle cx="24" cy="13" r="1.9" opacity="0.85"/>
          <circle cx="34" cy="24" r="2.1" opacity="0.9"/>
          <circle cx="24" cy="35" r="1.8" opacity="0.75"/>
          <circle cx="14" cy="24" r="2.0" opacity="0.8"/>
        </g>
        <circle cx="24" cy="24" r="4.2" class="orb-pulse"/>
      </svg>`;
  }

  return {
    svg: svg,
    thinkingOrb: thinkingOrb,
    ICONS: ICONS,
  };
}));
