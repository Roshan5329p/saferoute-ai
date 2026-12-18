import React, { useEffect, useMemo, useRef } from "react";
import { StyleSheet, View, ViewStyle } from "react-native";
import { WebView } from "react-native-webview";

const TypedWebView = WebView as unknown as React.ComponentType<any>;

export interface MapHazardMarker {
  report_id?: string;
  category: string;
  status: string;
  lat: number;
  lon: number;
  description?: string;
}

export interface SafeRouteMapProps {
  center?: { lat: number; lon: number };
  zoom?: number;
  currentLocation?: { lat: number; lon: number } | null;
  roadSegmentsGeoJson?: any | null;
  routes?: any[];
  selectedRouteId?: string | null;
  hazards?: MapHazardMarker[];
  interactive?: boolean;
  onSelectSegment?: (segmentId: string) => void;
  style?: ViewStyle;
}

const MAPLIBRE_HTML = `<!doctype html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no"/>
  <link href="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css" rel="stylesheet"/>
  <script src="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js"></script>
  <style>
    html, body, #map { margin:0; padding:0; width:100%; height:100%; background:#102F36; overflow:hidden; font-family:system-ui,-apple-system,sans-serif; }
    .legend { position:absolute; bottom:10px; left:10px; background:rgba(16,47,54,0.9); color:#F4F3E9; padding:6px 10px; border-radius:10px; font-size:10px; display:flex; gap:8px; border:1px solid rgba(216,239,240,0.2); pointer-events:none; }
    .dot { display:inline-block; width:8px; height:8px; border-radius:999px; margin-right:3px; vertical-align:middle; }
    .user-puck { width:16px; height:16px; border-radius:999px; background:#E6FF58; border:3px solid #102F36; box-shadow:0 0 0 4px rgba(230,255,88,0.35); }
    .hz-pin { width:14px; height:14px; border-radius:999px; border:2px solid #fff; box-shadow:0 2px 6px rgba(0,0,0,0.45); }
  </style>
</head>
<body>
  <div id="map"></div>
  <div class="legend">
    <span><i class="dot" style="background:#16A34A"></i>Low</span>
    <span><i class="dot" style="background:#D97706"></i>Med</span>
    <span><i class="dot" style="background:#DC2626"></i>High</span>
    <span><i class="dot" style="background:#64748B"></i>Unknown</span>
  </div>
  <script>
    const map = new maplibregl.Map({
      container: 'map',
      style: 'https://tiles.openfreemap.org/styles/liberty',
      center: [80.2337, 12.9915],
      zoom: 12.5,
      attributionControl: true
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');

    let ready = false;
    let pendingState = null;
    let userMarker = null;
    let hazardMarkers = [];

    function initLayers() {
      if (!map.getSource('road-segments')) {
        map.addSource('road-segments', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
        map.addLayer({
          id: 'road-segments-line',
          type: 'line',
          source: 'road-segments',
          paint: {
            'line-color': [
              'match', ['get', 'final_risk_tier'],
              'LOW', '#16A34A',
              'MEDIUM', '#D97706',
              'HIGH', '#DC2626',
              '#64748B'
            ],
            'line-width': ['case', ['==', ['get', 'final_risk_tier'], 'HIGH'], 6, 4],
            'line-opacity': 0.9
          }
        });
        map.on('click', 'road-segments-line', (e) => {
          const feat = e.features && e.features[0];
          if (feat && feat.properties && feat.properties.segment_id && window.ReactNativeWebView) {
            window.ReactNativeWebView.postMessage(JSON.stringify({ type: 'select_segment', segment_id: feat.properties.segment_id }));
          }
        });
      }
      if (!map.getSource('alt-routes')) {
        map.addSource('alt-routes', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
        map.addLayer({
          id: 'alt-routes-line',
          type: 'line',
          source: 'alt-routes',
          paint: {
            'line-color': '#9EC0C4',
            'line-width': 4,
            'line-dasharray': [2, 1.5],
            'line-opacity': 0.65
          }
        });
      }
      if (!map.getSource('selected-route-segments')) {
        map.addSource('selected-route-segments', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
        map.addLayer({
          id: 'selected-route-casing',
          type: 'line',
          source: 'selected-route-segments',
          paint: { 'line-color': '#102F36', 'line-width': 9, 'line-opacity': 0.75 }
        });
        map.addLayer({
          id: 'selected-route-line',
          type: 'line',
          source: 'selected-route-segments',
          paint: {
            'line-color': ['coalesce', ['get', 'risk_color'], '#E6FF58'],
            'line-width': 5.5,
            'line-opacity': 0.98
          }
        });
        map.on('click', 'selected-route-line', (e) => {
          const feat = e.features && e.features[0];
          if (feat && feat.properties && feat.properties.segment_id && window.ReactNativeWebView) {
            window.ReactNativeWebView.postMessage(JSON.stringify({ type: 'select_segment', segment_id: feat.properties.segment_id }));
          }
        });
      }
    }

    function applyState(state) {
      if (!ready) { pendingState = state; return; }
      initLayers();
      if (state.center) {
        map.easeTo({ center: [state.center.lon, state.center.lat], zoom: state.zoom || map.getZoom(), duration: 400 });
      }
      if (state.currentLocation) {
        if (!userMarker) {
          const el = document.createElement('div');
          el.className = 'user-puck';
          userMarker = new maplibregl.Marker({ element: el }).setLngLat([state.currentLocation.lon, state.currentLocation.lat]).addTo(map);
        } else {
          userMarker.setLngLat([state.currentLocation.lon, state.currentLocation.lat]);
        }
      }
      if (state.roadSegmentsGeoJson && map.getSource('road-segments')) {
        map.getSource('road-segments').setData(state.roadSegmentsGeoJson);
      }
      if (state.altRoutesGeoJson && map.getSource('alt-routes')) {
        map.getSource('alt-routes').setData(state.altRoutesGeoJson);
      }
      if (state.selectedSegmentsGeoJson && map.getSource('selected-route-segments')) {
        map.getSource('selected-route-segments').setData(state.selectedSegmentsGeoJson);
        if (state.fitBounds && state.selectedSegmentsGeoJson.features.length > 0) {
          const b = new maplibregl.LngLatBounds();
          state.selectedSegmentsGeoJson.features.forEach(f => {
            (f.geometry.coordinates || []).forEach(c => b.extend(c));
          });
          if (!b.isEmpty()) map.fitBounds(b, { padding: 42, duration: 500 });
        }
      }
      hazardMarkers.forEach(m => m.remove());
      hazardMarkers = [];
      (state.hazards || []).forEach(h => {
        const el = document.createElement('div');
        el.className = 'hz-pin';
        el.style.background = h.status === 'verified' ? '#DC2626' : '#D97706';
        const marker = new maplibregl.Marker({ element: el })
          .setLngLat([h.lon, h.lat])
          .setPopup(new maplibregl.Popup({ offset: 14 }).setHTML(
            '<b>' + (h.category || 'hazard').replace(/_/g,' ') + '</b><br/>' +
            (h.status === 'verified' ? 'Verified hazard' : 'Unverified community report')
          ))
          .addTo(map);
        hazardMarkers.push(marker);
      });
    }

    map.on('load', () => {
      ready = true;
      initLayers();
      if (pendingState) applyState(pendingState);
    });

    window.updateSafeRouteMap = applyState;
  </script>
</body>
</html>`;

export function SafeRouteMap({
  center,
  zoom = 13,
  currentLocation,
  roadSegmentsGeoJson,
  routes,
  selectedRouteId,
  hazards,
  interactive = true,
  onSelectSegment,
  style,
}: SafeRouteMapProps) {
  const webRef = useRef<any>(null);

  const payload = useMemo(() => {
    const selected = (routes || []).find((r) => r.route_id === selectedRouteId) || routes?.[0];
    const altFeatures = (routes || [])
      .filter((r) => !selected || r.route_id !== selected.route_id)
      .map((r) => ({
        type: "Feature",
        geometry: r.geometry,
        properties: { route_id: r.route_id },
      }));
    const selectedSegFeatures = (selected?.segments || []).map((s: any) => ({
      type: "Feature",
      geometry: s.geometry,
      properties: {
        segment_id: s.segment_id,
        final_risk_tier: s.final_risk_tier,
        risk_color: s.risk_color,
      },
    }));

    return {
      center: center || currentLocation || { lat: 12.9915, lon: 80.2337 },
      zoom,
      currentLocation,
      roadSegmentsGeoJson: roadSegmentsGeoJson || { type: "FeatureCollection", features: [] },
      altRoutesGeoJson: { type: "FeatureCollection", features: altFeatures },
      selectedSegmentsGeoJson: { type: "FeatureCollection", features: selectedSegFeatures },
      fitBounds: Boolean(selectedSegFeatures.length > 0),
      hazards: hazards || [],
    };
  }, [center, currentLocation, hazards, roadSegmentsGeoJson, routes, selectedRouteId, zoom]);

  useEffect(() => {
    const js = `window.updateSafeRouteMap && window.updateSafeRouteMap(${JSON.stringify(payload)}); true;`;
    webRef.current?.injectJavaScript(js);
  }, [payload]);

  return (
    <View style={[styles.container, style]} pointerEvents={interactive ? "auto" : "none"}>
      <TypedWebView
        ref={webRef}
        source={{ html: MAPLIBRE_HTML }}
        style={styles.webview}
        javaScriptEnabled
        domStorageEnabled
        scrollEnabled={false}
        onLoadEnd={() => {
          const js = `window.updateSafeRouteMap && window.updateSafeRouteMap(${JSON.stringify(payload)}); true;`;
          webRef.current?.injectJavaScript(js);
        }}
        onMessage={(ev: { nativeEvent: { data: string } }) => {
          try {
            const msg = JSON.parse(ev.nativeEvent.data);
            if (msg.type === "select_segment" && msg.segment_id && onSelectSegment) {
              onSelectSegment(String(msg.segment_id));
            }
          } catch {
            // Ignore malformed WebView message
          }
        }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    overflow: "hidden",
    backgroundColor: "#102F36",
  },
  webview: {
    flex: 1,
    backgroundColor: "transparent",
  },
});
