/** Response shapes of the FastAPI service (subset used by the UI). */

export interface CountyValue {
  county_fips: string;
  county_name: string;
  state_abbr: string;
  year: number;
  value: number | null;
  low_ci: number | null;
  high_ci: number | null;
  total_population: number | null;
  lat: number | null;
  lon: number | null;
}

export interface PlacesMeasure {
  measure_id: string;
  measure: string;
  short_name: string;
  category: string;
  year: number;
  release: string;
  counties: number;
  full_name: string | null;
  brfss_frequency: string | null;
  cdi_question_id: string | null;
}

export interface CdiValue {
  question_id: string;
  question: string;
  location_abbr: string;
  location_name: string;
  year_start: number;
  value: number | null;
  low_ci: number | null;
  high_ci: number | null;
  footnote: string | null;
}

/** Dataset keys the publisher has updated since our download, and those we could not ask about. */
export interface SourceUpdates {
  newer: string[];
  unchecked: string[];
}

export interface Overview {
  geography: string;
  geography_name: string;
  diabetes?: {
    year: number;
    value: number | null;
    low_ci: number | null;
    high_ci: number | null;
    us: number | null;
    series: { location_abbr: string; year_start: number; value: number; low_ci: number; high_ci: number }[];
  };
  hospitals: { total: number; rated: number; mean_rating: number | null };
  spending?: { year: number; std_per_capita: number; us_std_per_capita: number | null };
  counts: { counties: number; places_rows: number; hospital_measure_rows: number; studies: number };
}

export interface Hospital {
  facility_id: string;
  facility_name: string;
  address: string | null;
  city: string | null;
  state: string;
  zip_code: string | null;
  county_name: string | null;
  hospital_type: string | null;
  ownership: string | null;
  emergency_services: string | null;
  /** 1 when CMS lists emergency services or the hospital reports emergency wait times to CMS. */
  has_emergency_dept: 0 | 1;
  overall_rating: number | null;
  rating_footnote: string | null;
  total_discharges: number | null;
  total_medicare_payment: number | null;
  bene_avg_risk_score: number | null;
  inpatient_year: number | null;
}

export interface HospitalMeasure {
  dataset_id: string;
  measure_id: string;
  measure_name: string;
  score: number | null;
  score_text: string | null;
  compared_to_national: string | null;
  denominator: number | null;
  start_date: string | null;
  end_date: string | null;
  unit: string;
  direction: string;
}

export interface MeasureCatalogItem {
  dataset_id: string;
  measure_id: string;
  measure_name: string;
  start_date: string | null;
  end_date: string | null;
  hospitals_reporting: number;
  unit: string;
  direction: string;
}

export interface SpendingRow {
  year: number;
  geo_level: string;
  geo_key: string;
  state_abbr: string | null;
  county_fips: string | null;
  county_name: string | null;
  benes_ffs: number | null;
  payment_per_capita: number | null;
  std_payment_per_capita: number | null;
  ip_stays_per_1000: number | null;
  er_visits_per_1000: number | null;
  readmission_rate: number | null;
  ma_participation_rate: number | null;
  [key: string]: string | number | null;
}

export interface Study {
  nct_id: string;
  brief_title: string;
  overall_status: string;
  status_label: string;
  phases: string | null;
  phase_label: string;
  study_type: string | null;
  conditions: string | null;
  interventions: string | null;
  intervention_types: string | null;
  lead_sponsor: string | null;
  sponsor_class: string | null;
  enrollment: number | null;
  enrollment_type: string | null;
  start_date: string | null;
  start_year: number | null;
  primary_completion_date: string | null;
  completion_date: string | null;
  first_posted: string | null;
  last_updated: string | null;
  n_locations: number | null;
  n_us_locations: number | null;
  url: string;
}

/* ------------------------------------------------------------------ Data science lab */

export type LabKind = "places" | "places_medicare" | "hospitals";

export interface LabRequest {
  kind: LabKind;
  value_type: "AgeAdjPrv" | "CrdPrv";
  state: string;
}

export interface LabFrameInfo {
  variables: { key: string; label: string }[];
  defaults: string[];
  units: number;
  id_cols: string[];
  grouped: boolean;
  notes: string[];
  link: { places_counties: number; matched: number; year: number } | null;
}

export interface DescribeRow {
  variable: string;
  n: number;
  missing: number;
  missing_pct: number;
  mean: number | null;
  sd: number | null;
  median: number | null;
  q1: number | null;
  q3: number | null;
  iqr: number | null;
}

export interface MissingRow {
  variable: string;
  missing: number;
  missing_pct: number;
  complete_rows_if_used: number;
}

export interface LabExplore {
  describe: DescribeRow[];
  missing: MissingRow[];
  rows: Record<string, string | number | null>[];
  labels: Record<string, string>;
  /** Percent missing per variable within each state (national frames only). */
  missing_by_group?: Record<string, string | number | null>[];
}

export interface CorrelationPair {
  var_a: string;
  var_b: string;
  n: number;
  r: number | null;
  ci_low: number | null;
  ci_high: number | null;
  p_value: number | null;
  p_adjusted: number | null;
}

export interface LabCorrelations {
  variables: string[];
  labels: Record<string, string>;
  matrix: (number | null)[][];
  pairs: CorrelationPair[];
  n_tests: number;
}

export interface LabModel {
  model_type: string;
  target: string;
  features: string[];
  labels: Record<string, string>;
  n_train: number;
  n_test: number;
  n_splits: number;
  lost_to_guessing: number;
  split: string;
  /** Medians over the splits. The middle 95% of splits score between r2_low and r2_high. */
  metrics: { split: string; r2: number | null; r2_low: number | null; r2_high: number | null; mae: number | null; rmse: number | null }[];
  importance: { feature: string; importance_mean: number; importance_sd: number; std_coefficient?: number | null }[];
  predictions: { actual: number; predicted: number }[];
  warnings: string[];
  /** Set when the target and a predictor come from the same calculation, which inflates the score. */
  shared_inputs: string | null;
}

export interface TrialResults {
  search: TrialSearchRecord;
  studies: Study[];
  locations: StudyLocation[];
  conditions: { nct_id: string; condition: string }[];
}

export interface TrialSearchOutcome {
  search_key: string;
  from_cache: boolean;
  total_count: number | null;
  fetched: number;
}

export interface StudyLocation {
  nct_id: string;
  facility: string | null;
  city: string | null;
  state: string | null;
  state_abbr: string | null;
  country: string | null;
  lat: number | null;
  lon: number | null;
}

export interface TrialSearchRecord {
  search_key: string;
  description: string;
  total_count: number | null;
  fetched_count: number;
  data_timestamp: string | null;
  retrieved_at: string;
  params: string;
}

export interface SourceRecord {
  key: string;
  source: string;
  title: string;
  dataset_id: string;
  period: string;
  landing_page: string;
  dictionary_url: string;
  source_updated_at: string | null;
  retrieved_at: string | null;
  group: string;
  table: string;
  geography: string;
  methodology: string;
  terms: string;
  api_endpoint: string;
  rows_loaded: number;
  last_success_at: string | null;
  last_failure_at: string | null;
  status: "loaded" | "failed" | "empty";
}

export type GeoJson = {
  type: "FeatureCollection";
  features: { type: "Feature"; properties: { GEOID: string; NAME: string; STUSAB?: string }; geometry: GeoJSON.Geometry }[];
};
