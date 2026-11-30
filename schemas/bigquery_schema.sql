-- Walmart Rogers Supercenter #2154 — Google BigQuery Operational Warehouse Schema
-- Dataset default: `walmart_store_ops_2154` (substituted by scripts/setup_bigquery.sh)

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_department_performance (
  department_id STRING NOT NULL,
  department_name STRING NOT NULL,
  division STRING NOT NULL,
  coach_name STRING,
  team_lead_name STRING,
  shift_date STRING NOT NULL,
  sales_plan_usd FLOAT64 NOT NULL,
  sales_actual_usd FLOAT64 NOT NULL,
  cogs_usd FLOAT64 NOT NULL,
  budgeted_ops_labor_usd FLOAT64 NOT NULL,
  actual_ops_labor_usd FLOAT64 NOT NULL,
  markdown_cvp_usd FLOAT64 NOT NULL,
  transactions_count INT64 NOT NULL,
  osca_checks_total INT64 NOT NULL,
  osca_in_stock_count INT64 NOT NULL,
  opd_ordered_units INT64 NOT NULL,
  opd_first_time_picked_units INT64 NOT NULL,
  avg_service_wait_minutes FLOAT64 NOT NULL,
  active_bays_or_lanes INT64 NOT NULL,
  total_bays_or_lanes INT64 NOT NULL,
  scheduled_appointments INT64 NOT NULL,
  operational_driver_note STRING,
  prior_day_sales_usd FLOAT64 NOT NULL,
  prior_day_transactions_count INT64 NOT NULL,
  prior_day_osca_checks_total INT64 NOT NULL,
  prior_day_osca_in_stock_count INT64 NOT NULL,
  prior_day_opd_ordered_units INT64 NOT NULL,
  prior_day_opd_first_time_picked_units INT64 NOT NULL,
  prior_day_avg_wait_minutes FLOAT64 NOT NULL,
  prior_day_markdown_cvp_usd FLOAT64 NOT NULL,
  wtd_sales_plan_usd FLOAT64 NOT NULL,
  wtd_sales_actual_usd FLOAT64 NOT NULL
)
OPTIONS(
  description = "Raw shift-level department sales, COGS, labor, OSCA, OPD, and bay/lane metrics for Store #2154"
);

-- Idempotent column upgrades when applying schema onto an existing dataset without dropping tables
-- (BigQuery ADD COLUMN requires omitting NOT NULL on existing tables; seed_bigquery.py enforces REQUIRED on WRITE_TRUNCATE)
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS prior_day_sales_usd FLOAT64;
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS prior_day_transactions_count INT64;
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS prior_day_osca_checks_total INT64;
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS prior_day_osca_in_stock_count INT64;
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS prior_day_opd_ordered_units INT64;
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS prior_day_opd_first_time_picked_units INT64;
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS prior_day_avg_wait_minutes FLOAT64;
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS prior_day_markdown_cvp_usd FLOAT64;
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS wtd_sales_plan_usd FLOAT64;
ALTER TABLE IF EXISTS `walmart_store_ops_2154`.fact_department_performance ADD COLUMN IF NOT EXISTS wtd_sales_actual_usd FLOAT64;

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_hourly_store_pulse (
  department_id STRING NOT NULL,
  hour_slot STRING NOT NULL,
  hour_order INT64 NOT NULL,
  sales_usd FLOAT64 NOT NULL,
  customer_count INT64 NOT NULL,
  avg_wait_minutes FLOAT64 NOT NULL,
  open_tasks_snapshot INT64 NOT NULL
)
OPTIONS(
  description = "Intra-day hourly sales, traffic, wait-time, and open task pulse curves for Store #2154"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_associate_schedules (
  associate_id STRING NOT NULL,
  win_number STRING NOT NULL,
  full_name STRING NOT NULL,
  role_title STRING NOT NULL,
  home_department_id STRING NOT NULL,
  shift_date STRING NOT NULL,
  scheduled_start STRING NOT NULL,
  scheduled_end STRING NOT NULL,
  scheduled_hours FLOAT64 NOT NULL,
  wtd_worked_hours FLOAT64 NOT NULL,
  attendance_status STRING NOT NULL,
  certifications STRING,
  current_assigned_zone STRING,
  teams_handle STRING,
  shift_note STRING
)
OPTIONS(
  description = "Associate shift roster, attendance status, WTD hours, and TIA/PLE certifications for Store #2154"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.dim_skus (
  sku_id STRING NOT NULL,
  wm_item_number STRING NOT NULL,
  upc STRING NOT NULL,
  product_name STRING NOT NULL,
  brand STRING NOT NULL,
  department_id STRING NOT NULL,
  division STRING NOT NULL,
  subcategory STRING,
  spec_detail STRING,
  unit_cost_usd FLOAT64 NOT NULL,
  retail_price_usd FLOAT64 NOT NULL,
  on_hand_qty INT64 NOT NULL,
  sales_floor_qty INT64 NOT NULL,
  backroom_bin_code STRING,
  backroom_qty INT64 NOT NULL,
  reserved_appointment_qty INT64 NOT NULL,
  in_transit_qty INT64 NOT NULL,
  daily_velocity_units FLOAT64 NOT NULL
)
OPTIONS(
  description = "SKU item master with floor/backroom inventory, appointment reservations, and in-transit units"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.sku_relationship_graph (
  source_sku_id STRING NOT NULL,
  relation_type STRING NOT NULL,
  target_sku_id STRING NOT NULL,
  rationale STRING
)
OPTIONS(
  description = "Directional SKU substitution, price-match upgrade, and cross-sell relationship graph"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_inbound_trucks (
  trailer_id STRING NOT NULL,
  carrier STRING NOT NULL,
  origin_dc STRING NOT NULL,
  freight_type STRING NOT NULL,
  dock_door STRING NOT NULL,
  scheduled_arrival STRING NOT NULL,
  actual_or_eta_arrival STRING NOT NULL,
  unload_status STRING NOT NULL,
  seal_number STRING,
  total_pallets INT64 NOT NULL,
  total_cases INT64 NOT NULL,
  priority_note STRING
)
OPTIONS(
  description = "Inbound HVDC, RDC, FDD, and Tire & Auto DC trailer arrivals and dock door unload status"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_truck_manifest_lines (
  trailer_id STRING NOT NULL,
  line_number INT64 NOT NULL,
  sku_id STRING NOT NULL,
  product_name STRING NOT NULL,
  department_id STRING NOT NULL,
  pallet_id STRING NOT NULL,
  cases_qty INT64 NOT NULL,
  units_qty INT64 NOT NULL,
  staging_priority STRING
)
OPTIONS(
  description = "Pallet-level SKU manifest lines across inbound trailers for Store #2154"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_mywalmart_tasks (
  task_id STRING NOT NULL,
  title STRING NOT NULL,
  department_id STRING NOT NULL,
  category STRING NOT NULL,
  assigned_associate_id STRING,
  assigned_associate_name STRING,
  assigned_role STRING,
  shift_window STRING NOT NULL,
  priority STRING NOT NULL,
  status STRING NOT NULL,
  sla_due_time STRING NOT NULL,
  created_at STRING NOT NULL,
  completed_at STRING,
  source_system STRING,
  task_notes STRING
)
OPTIONS(
  description = "MyWalmart open operational/compliance task backlog and completed historical tasks"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_shift_handoff_notes (
  handoff_id STRING NOT NULL,
  shift_date STRING NOT NULL,
  created_at STRING NOT NULL,
  from_shift STRING NOT NULL,
  to_shift STRING NOT NULL,
  author_name STRING NOT NULL,
  author_role STRING,
  department_id STRING NOT NULL,
  priority_level STRING NOT NULL,
  summary_notes STRING NOT NULL,
  unresolved_task_ids STRING,
  acknowledged_by STRING
)
OPTIONS(
  description = "Shift-to-shift Coach handoff log entries and unresolved MyWalmart task references"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.dim_one_walmart_kb (
  doc_id STRING NOT NULL,
  title STRING NOT NULL,
  doc_type STRING NOT NULL,
  category STRING NOT NULL,
  department_id STRING NOT NULL,
  effective_date STRING NOT NULL,
  summary STRING NOT NULL,
  policy_rules_text STRING NOT NULL,
  escalation_owner_role STRING
)
OPTIONS(
  description = "One Walmart Standard Operating Procedures (SOPs) and compliance policy knowledge base"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_teams_messages (
  message_id STRING NOT NULL,
  sent_at STRING NOT NULL,
  sender_name STRING NOT NULL,
  recipient_or_channel STRING NOT NULL,
  urgency STRING NOT NULL,
  related_department_id STRING,
  linked_task_id STRING,
  message_body STRING NOT NULL,
  delivery_status STRING NOT NULL
)
OPTIONS(
  description = "Store #2154 Microsoft Teams operational channel and direct dispatch messages"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_amp_communications (
  amp_id STRING NOT NULL,
  title STRING NOT NULL,
  category STRING NOT NULL,
  source_org STRING NOT NULL,
  target_roles STRING NOT NULL,
  department_id STRING NOT NULL,
  priority STRING NOT NULL,
  visibility_tier STRING NOT NULL,
  effective_date STRING NOT NULL,
  due_date STRING,
  status STRING NOT NULL,
  summary_text STRING NOT NULL,
  action_required_text STRING
)
OPTIONS(
  description = "Store #2154 AMP (Actionable Management Portal) corporate compliance and merchandising communications"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_store_calendar_events (
  event_id STRING NOT NULL,
  event_date STRING NOT NULL,
  start_time STRING NOT NULL,
  end_time STRING NOT NULL,
  title STRING NOT NULL,
  event_type STRING NOT NULL,
  department_id STRING NOT NULL,
  organizer_name STRING,
  required_attendees STRING,
  location STRING,
  prep_notes STRING
)
OPTIONS(
  description = "Store #2154 daily leadership huddles, compliance cutoffs, vendor windows, and Market Director walks"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_external_signals (
  signal_id STRING NOT NULL,
  signal_type STRING NOT NULL,
  severity STRING NOT NULL,
  effective_window STRING NOT NULL,
  headline STRING NOT NULL,
  affected_departments STRING NOT NULL,
  quantitative_indicator STRING,
  operational_context_note STRING
)
OPTIONS(
  description = "Local weather advisories, corridor traffic alerts, competitor stockouts, and community events impacting Store #2154"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.fact_customer_feedback (
  feedback_id STRING NOT NULL,
  submitted_at STRING NOT NULL,
  channel STRING NOT NULL,
  department_id STRING NOT NULL,
  star_rating INT64 NOT NULL,
  sentiment STRING NOT NULL,
  topic_tag STRING NOT NULL,
  related_sku_id STRING,
  customer_ref STRING,
  customer_verbatim STRING NOT NULL,
  resolution_status STRING NOT NULL
)
OPTIONS(
  description = "Store #2154 post-visit ACC surveys, OPD 5-star app reviews, and in-store receipt feedback"
);

CREATE TABLE IF NOT EXISTS `walmart_store_ops_2154`.dim_manager_profiles (
  manager_id STRING NOT NULL,
  manager_name STRING NOT NULL,
  role_title STRING NOT NULL,
  store_id STRING NOT NULL,
  store_name STRING NOT NULL,
  owned_divisions STRING NOT NULL,
  owned_departments STRING NOT NULL,
  default_shift_start STRING NOT NULL,
  brief_snapshot_id STRING,
  brief_generated_at STRING,
  brief_data_cutoff_at STRING,
  personalization_maturity STRING NOT NULL,
  preferred_layout_style STRING NOT NULL,
  preferred_detail_level STRING NOT NULL,
  priority_focus_topics STRING,
  learned_preferences_json STRING NOT NULL,
  updated_at STRING NOT NULL
)
OPTIONS(
  description = "Store #2154 leadership profiles, division/department ownership, and adaptive daily brief preferences"
);
