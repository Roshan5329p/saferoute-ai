export type VehicleCategory = "two_wheeler" | "car" | "heavy_vehicle";

export interface UserProfile {
  user_id: string;
  email: string;
  full_name: string;
  role: "rider" | "authority_admin" | string;
  preferred_voice_alerts?: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface AuthResponse {
  access_token: string;
  token_type?: string;
  user: UserProfile;
}

export interface VehicleProfile {
  vehicle_id: string;
  user_id?: string;
  category: VehicleCategory;
  label: string;
  height_m?: number | null;
  weight_tons?: number | null;
  width_m?: number | null;
  is_active: boolean;
  created_at?: string;
}

export interface HgvSpecs {
  height_m: number;
  weight_tons: number;
  width_m: number;
}

export interface PlaceResult {
  name: string;
  display_name: string;
  lat: number;
  lon: number;
  osm_type?: string;
  osm_id?: number;
  category?: string;
  provider?: string;
}

export interface GeoJsonPoint {
  type: "Point";
  coordinates: [number, number];
}

export interface GeoJsonLineString {
  type: "LineString";
  coordinates: [number, number][];
}

export interface HazardSummary {
  report_id: string;
  category: string;
  location?: GeoJsonPoint | null;
  location_precision?: string;
  segment_id?: string | null;
  status: "pending" | "verified" | "rejected" | "resolved" | string;
  is_verified: boolean;
  trust_label: string;
  confirmations_count: number;
  reported_at?: string | null;
  expires_at?: string | null;
  freshness_status?: "fresh" | "aging" | "stale" | "expired" | string;
  distance_m?: number | null;
  // Private owner/admin-only optional fields
  description?: string;
  image_url?: string | null;
  can_resolve?: boolean;
  age_hours?: number | null;
}

export interface RoadSegmentFeature {
  type: "Feature";
  geometry: GeoJsonLineString | null;
  properties: Record<string, string | number | boolean | null | undefined> & {
    segment_id: string;
    road_geometry?: string | null;
  };
}

export interface RoadSegmentsGeoJson {
  type: "FeatureCollection";
  count: number;
  features: RoadSegmentFeature[];
}

export interface ShapExplanation {
  feature: string;
  direction: "increases_risk" | "decreases_risk" | "neutral";
  impact: number;
  human_readable: string;
}

export interface AuxiliarySpeedSeverity {
  is_auxiliary_cross_domain: boolean;
  domain: string;
  model_version: string;
  predicted_tier: "LOW" | "MEDIUM" | "HIGH";
  class_probabilities: Record<string, number>;
  ksi_probability: number;
  top_explanations: ShapExplanation[];
  disclaimer: string;
}

export interface MLPrediction {
  segment_id?: string | null;
  status: "OK" | "INSUFFICIENT_DATA";
  ml_risk_tier: "LOW" | "MEDIUM" | "HIGH" | "UNKNOWN";
  class_probabilities?: Record<string, number> | null;
  max_class_probability: number;
  feature_completeness: number;
  calibration_status?: "uncalibrated" | "calibrated" | string;
  test_ece?: number | null;
  test_brier_score?: number | null;
  ood_flags?: string[];
  is_experimental_advisory?: boolean;
  insufficient_reasons?: string[];
  top_explanations?: ShapExplanation[];
  model_version: string;
  dataset_source: string;
  prediction_timestamp_utc: string;
  auxiliary_speed_severity?: AuxiliarySpeedSeverity | null;
  disclaimers?: string[];
}

export interface SegmentSafetyProfile {
  segment: {
    segment_id: string;
    name?: string | null;
    highway_class?: string | null;
    road_geometry?: string | null;
    surface?: string | null;
    width_m?: number | null;
    is_bridge?: boolean;
  };
  selected_vehicle: VehicleCategory;
  compatibility_status: "COMPATIBLE" | "PROHIBITED" | "UNKNOWN_COMPATIBILITY";
  is_vehicle_prohibited: boolean;
  prohibition_reasons: string[];
  final_risk_tier: "LOW" | "MEDIUM" | "HIGH" | "UNKNOWN";
  risk_color: string;
  risk_score: number | null;
  risk_score_type?: string;
  map_match_status?: string;
  data_state?: string;
  data_confidence: string;
  ml_scoring_mode?: string;
  speed_advisory?: {
    tagged_osm_maxspeed_kmh: number | null;
    source: string;
    advisory_text: string;
  };
  ml_prediction: MLPrediction;
  contextual_assessment: {
    assessment_type: string;
    weather: {
      status: string;
      canonical_weather?: string;
      temperature_c?: number | null;
      road_surface?: string;
    };
    adjustments: Array<{ rule: string; detail: string }>;
    hgv_prohibited: boolean;
    recommended_precautions: string[];
  };
  verified_hazards: HazardSummary[];
  unverified_reports: HazardSummary[];
  evidence_sources: string[];
  last_updated_utc: string;
}

export interface AssessedRouteSegment {
  seq_order: number;
  segment_id: string;
  name?: string | null;
  length_m: number;
  map_match_status?: string;
  compatibility_status?: string;
  is_vehicle_prohibited: boolean;
  final_risk_tier: "LOW" | "MEDIUM" | "HIGH" | "UNKNOWN";
  risk_color: string;
  risk_score: number | null;
  data_state?: string;
  data_confidence: string;
  geometry: GeoJsonLineString;
}

export interface AnalyzedRoute {
  route_id: string;
  alternative_index: number;
  provider: string;
  vehicle_category: VehicleCategory;
  compatibility_status?: string;
  vehicle_compatible: boolean;
  prohibition_reasons?: string[];
  distance_m: number;
  duration_s: number;
  route_risk_label: "LOW" | "MEDIUM" | "HIGH" | "PROHIBITED" | "INSUFFICIENT_DATA" | string;
  composite_risk_score: number | null;
  max_segment_risk_score?: number | null;
  known_coverage_pct: number;
  outside_corridor_coverage?: boolean;
  baseline_comparison?: {
    baseline_type: string;
    comparable: boolean;
    delta_distance_m?: number;
    delta_duration_s?: number;
    delta_high_risk_m?: number;
    reason?: string;
  };
  exposure_breakdown_m: {
    low_risk_m: number;
    medium_risk_m: number;
    high_risk_m: number;
    unknown_m: number;
  };
  high_risk_segment_count: number;
  prohibited_segments_count: number;
  verified_hazards_count: number;
  unverified_reports_count: number;
  assessed_at_utc?: string;
  geometry: GeoJsonLineString;
  segments: AssessedRouteSegment[];
}

export interface RouteAnalysisResponse {
  route_status: "COMPLIANT_ROUTES_AVAILABLE" | "NO_COMPLIANT_ROUTE" | string;
  vehicle_category: VehicleCategory;
  count: number;
  compliant_routes_count?: number;
  prohibited_routes_count?: number;
  prohibition_summary?: string[];
  fastest_route_id: string | null;
  recommended_route_id: string | null;
  tradeoff_explanation: string;
  routes: AnalyzedRoute[];
}

export interface JourneyRecord {
  journey_id: string;
  dest_name?: string | null;
  vehicle_category: VehicleCategory | string;
  distance_traveled_m: number;
  alerts_triggered_count: number;
  started_at: string;
}

export interface AuditLogItem {
  log_id: string;
  actor_id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  created_at: string;
}

export interface MLModelCardEntry {
  version: string;
  algorithm: string;
  dataset_name: string;
  is_auxiliary_cross_domain?: boolean;
  winner_test_metrics?: {
    accuracy?: number;
    macro_f1?: number;
    roc_auc_ovr_macro?: number | null;
    high_risk_recall?: number;
    top_label_ece?: number;
    brier_score_multiclass?: number;
    fatal_false_negatives?: {
      fatal_support: number;
      fatal_missed_total: number;
      fatal_missed_rate: number;
    };
    confusion_matrix_labels?: string[];
    confusion_matrix?: number[][];
  };
  shap_global_top15?: Array<{
    feature: string;
    mean_abs_shap: number;
  }>;
}

export interface AdminAnalyticsOverview {
  generated_at_utc: string;
  reports_summary: {
    total: number;
    by_status: Record<string, number>;
    by_category: Record<string, number>;
    freshness_buckets: {
      under_24h: number;
      "1_to_7_days": number;
      over_7_days: number;
    };
    top_reported_segments: Array<{ segment_id: string; reports_count: number }>;
  };
  data_coverage: {
    road_segments_count: number;
    registered_users_count: number;
    generated_routes_count: number;
    recorded_journeys_count: number;
  };
  ml_models: MLModelCardEntry[];
}

export function getErrorMessage(err: unknown, fallback = "Operation failed."): string {
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function createIdempotencyKey(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 100000)}`;
}
