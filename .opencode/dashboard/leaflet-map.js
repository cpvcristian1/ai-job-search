/**
 * leaflet-map.js — Mapa interactivo real para AutoJob portado desde C:\Users\cash\Desktop\Repos\altse
 * Usa Leaflet 1.9.4 + Leaflet.markercluster 1.5.3 + OpenStreetMap tiles.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.AutoJobMap = factory();
  }
}(typeof self !== 'undefined' ? self : this, function () {
  let mapInstance = null;
  let clusterGroup = null;
  let tileLayer = null;
  let tileErrorCount = 0;
  let onSelectCb = null;
  let onStatusCb = null;
  let currentContainer = null;
  let mountRetries = 0;
  let pendingClusters = null;
  let lastStatusTotal = null;

  function formatCompactCount(n) {
    const num = Number(n || 0);
    if (num >= 1000) return (num / 1000).toFixed(1).replace(/\.0$/, '') + 'k';
    return String(num);
  }

  function makePinIcon(count, isRemote) {
    const label = formatCompactCount(count);
    const cls = ['offer-cluster-pin'];
    if (count >= 100) cls.push('offer-cluster-pin--lg');
    if (isRemote) cls.push('offer-cluster-pin--remote');
    return L.divIcon({
      html: `<div class="${cls.join(' ')}">${label}</div>`,
      className: 'offer-cluster-icon',
      iconSize: count >= 100 ? [52, 52] : [44, 44],
      iconAnchor: count >= 100 ? [26, 26] : [22, 22],
    });
  }

  function mount(containerEl, opts) {
    if (!containerEl || typeof L === 'undefined') return null;
    onSelectCb = opts && opts.onSelectCluster ? opts.onSelectCluster : null;
    onStatusCb = opts && opts.onStatus ? opts.onStatus : null;
    currentContainer = containerEl;

    // Guard ported from altse: never initialize Leaflet into a zero-sized hidden box
    if (containerEl.clientWidth < 8 || containerEl.clientHeight < 8) {
      if (mountRetries < 12) {
        mountRetries += 1;
        setTimeout(() => mount(containerEl, opts), 80);
      }
      return null;
    }
    mountRetries = 0;

    if (mapInstance && currentContainer === containerEl) {
      invalidate();
      if (pendingClusters) {
        const queued = pendingClusters;
        pendingClusters = null;
        renderClusters(queued);
      }
      return mapInstance;
    }

    if (mapInstance) {
      try { mapInstance.remove(); } catch (_) {}
      mapInstance = null;
      clusterGroup = null;
    }

    tileErrorCount = 0;
    mapInstance = L.map(containerEl, {
      zoomControl: window.innerWidth > 860,
      tap: true,
      attributionControl: true,
    }).setView([40.4168, -3.7038], 5);

    tileLayer = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18,
      attribution: '© OpenStreetMap',
    }).addTo(mapInstance);

    tileLayer.on('tileerror', function () {
      tileErrorCount += 1;
      if (tileErrorCount >= 4 && onStatusCb) {
        onStatusCb('Mapa sin mosaicos de red; puedes tocar igualmente cualquier burbuja.');
      }
    });

    if (typeof L.markerClusterGroup === 'function') {
      clusterGroup = L.markerClusterGroup({
        maxClusterRadius: 52,
        showCoverageOnHover: false,
        spiderfyOnMaxZoom: false,
        zoomToBoundsOnClick: false,
        animate: false,
        chunkedLoading: true,
        iconCreateFunction: function (cluster) {
          const children = cluster.getAllChildMarkers();
          const total = children.reduce((acc, m) => acc + Number((m._clusterMeta && m._clusterMeta.count) || 1), 0);
          return makePinIcon(total, false);
        },
      });
      clusterGroup.on('clusterclick', function (ev) {
        const children = ev.layer.getAllChildMarkers();
        const total = children.reduce((acc, m) => acc + Number((m._clusterMeta && m._clusterMeta.count) || 1), 0);
        if (mapInstance.getZoom() < 6 && children.length > 1) {
          ev.layer.zoomToBounds({ padding: [36, 36] });
          return;
        }
        // Pick largest child hub in cluster or pass combined metadata
        const sorted = children.map(m => m._clusterMeta).filter(Boolean).sort((a, b) => (b.count || 0) - (a.count || 0));
        if (sorted.length && onSelectCb) {
          onSelectCb({
            hubId: sorted[0].id,
            hubIds: sorted.map(c => c.id),
            city: sorted.length > 1 ? `${sorted[0].city} y zona` : sorted[0].city,
            country: sorted[0].country,
            count: total,
          });
        }
      });
      mapInstance.addLayer(clusterGroup);
    }

    if (pendingClusters) {
      const queued = pendingClusters;
      pendingClusters = null;
      renderClusters(queued);
    }

    return mapInstance;
  }

  function renderClusters(clusters, totalOffers) {
    const list = Array.isArray(clusters) ? clusters : [];
    if (totalOffers != null) lastStatusTotal = totalOffers;
    if (!mapInstance) {
      pendingClusters = list;
      return;
    }
    pendingClusters = null;
    try { mapInstance.invalidateSize({ pan: false }); } catch (_) {}

    if (clusterGroup) {
      clusterGroup.clearLayers();
    }

    const markers = [];
    const bounds = [];
    for (let i = 0; i < list.length; i++) {
      const c = list[i];
      const lat = Number(c.lat);
      const lon = Number(c.lon);
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue;
      const m = L.marker([lat, lon], {
        icon: makePinIcon(c.count || 1, Boolean(c.is_virtual_hub)),
      });
      m._clusterMeta = c;
      m.on('click', function () {
        if (onSelectCb) {
          onSelectCb({
            hubId: c.id,
            hubIds: [c.id],
            city: c.city,
            country: c.country,
            count: c.count || 0,
          });
        }
      });
      markers.push(m);
      if (c.country === 'España') {
        bounds.push([lat, lon]);
      }
    }

    if (clusterGroup) {
      clusterGroup.addLayers(markers);
    } else {
      markers.forEach(m => m.addTo(mapInstance));
    }

    // Center safely on Spain if Spanish clusters exist, else all points
    const fitPts = bounds.length ? bounds : markers.map(m => m.getLatLng());
    if (fitPts.length > 1) {
      const sz = mapInstance.getSize();
      if (sz && sz.x >= 180 && sz.y >= 180) {
        mapInstance.fitBounds(fitPts, { padding: [32, 32], maxZoom: 6 });
      }
    } else if (fitPts.length === 1) {
      mapInstance.setView(fitPts[0], 6);
    }

    if (onStatusCb) {
      const countTxt = lastStatusTotal ? `${Number(lastStatusTotal).toLocaleString('es-ES')} ofertas en ${list.length} zonas · ` : '';
      onStatusCb(countTxt + 'Toca una burbuja para ver ofertas');
    }
    setTimeout(function () {
      if (mapInstance) {
        try { mapInstance.invalidateSize({ pan: false }); } catch (_) {}
      }
    }, 150);
  }

  function invalidate() {
    if (!mapInstance) return;
    setTimeout(function () {
      if (mapInstance) {
        try { mapInstance.invalidateSize({ pan: false }); } catch (_) {}
      }
    }, 60);
  }

  function destroy() {
    if (mapInstance) {
      try { mapInstance.remove(); } catch (_) {}
      mapInstance = null;
      clusterGroup = null;
      currentContainer = null;
      pendingClusters = null;
    }
  }

  return {
    mount: mount,
    renderClusters: renderClusters,
    invalidate: invalidate,
    destroy: destroy,
  };
}));
