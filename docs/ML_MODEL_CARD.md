# SafeRoute AI — ML Model Card & Honest Evaluation Report

**Phase:** 2 & Remediation P0.5 (ML Calibration, Spatial/Temporal Holdouts & Safety Gating)  
**Updated:** 2026-12-18  
**Selected Theme:** Safer Speeds on Rural Roads and Highways (IIT Madras Road Safety Hackathon)

---

## 1. Prediction Target & Scientific Scope

SafeRoute AI separates machine-learned severity estimation from deterministic road geometry/HGV rules and community hazard reports:

1. **Primary India-Native Model (`nhai_v1.0.0`):**
   - **Target:** Conditional crash severity classification given a collision context on Indian National Highways:
     - `LOW (0)`: Minor Injury or Property Damage Only (`Accident_Severity_C` codes 3, 4)
     - `MEDIUM (1)`: Grievous Injury (`Accident_Severity_C` code 2)
     - `HIGH (2)`: Fatal (`Accident_Severity_C` code 1)
   - **What it is NOT:** It is **not** a future accident probability predictor (open crash logs lack AADT traffic exposure denominators), and it is **not** a rule-based score.

2. **Auxiliary Cross-Domain Benchmark (`stats19_aux_v1.0.0`):**
   - **Target:** Conditional 3-class collision severity (`LOW` = Slight, `MEDIUM` = Serious, `HIGH` = Fatal) + binary KSI (`Fatal + Serious`) probability.
   - **Purpose:** Quantifies how posted speed limits (`speed_limit_kmh`), rural vs. urban environment, street lighting, road surface wetness, and vehicle class (`two_wheeler`, `car`, `heavy_vehicle`) interact in a large, high-precision dataset.
   - **Strict Isolation:** Always tagged `is_auxiliary_cross_domain: true` and `domain: "uk_dft_stats19_2023_2024"` in metadata and API responses. Never presented as Indian crash statistics or validated India domain transfer.

---

## 2. Dataset Audit & Leakage Prevention

### A. NHAI Selected Indian Highways Crash Dataset (Primary)
- **Source:** National Highways Authority of India (NHAI) Concessionaire logs compiled by Humera Khanum et al., *MethodsX* (2025), hosted on Zenodo ([DOI: 10.5281/zenodo.16946653](https://doi.org/10.5281/zenodo.16946653), file `ETP_4_New_Data_Accidents.csv`).
- **License:** CC BY 4.0.
- **Coverage:** 4 Indian National Highway corridors — Pune–Solapur (NH-65), Barwa-Adda–Panagarh (NH-2), **Chengapally–Walayar (Tamil Nadu)**, and Nagpur Region (2013–2023).
- **Critical Audit & Cleaning Findings (`ml/reports/eda_summary.json`):**
  - Raw rows: **8,116**
  - **Exact duplicate rows removed before any split:** **4,063** (the raw Zenodo CSV contains ~2× duplicated records; leaving them in would severely leak across train/test splits and inflate accuracy).
  - Pre-2013 anomalous year outlier removed (`year = 2003`): **1** row.
  - Clean unique crash rows: **4,052** (`LOW`: 2,250 | `MEDIUM`: 1,450 | `HIGH`: 352).
  - **Vehicle breakdown (V1):** Heavy Vehicle: 1,603 | Two-Wheeler: 1,096 | Car: 947 | Other: 406.
  - **Leakage columns strictly excluded:** `Causes_D` (post-crash police attribution such as overspeeding/drunken driving), `Vehicle_Type_Involved_J_V2` (75.83% missing, second colliding vehicle unknown prior to a crash), and exact `Accident_Location_A_Chainage_km` (retained only as a 10 km `chainage_block` grouping key for `StratifiedGroupKFold`).
  - **Temporal Split:**
    - Train (`2013–2018`): **3,247** crashes (`LOW`: 1,759 | `MEDIUM`: 1,213 | `HIGH`: 275)
    - Untouched Temporal Holdout Test (`2022–2023`): **805** crashes (`LOW`: 491 | `MEDIUM`: 237 | `HIGH`: 77)

### B. UK DfT STATS19 Road Safety Open Data (Auxiliary Cross-Domain)
- **Source:** UK Department for Transport (`dft-road-casualty-statistics-collision-2023/2024.csv` & `vehicle-2023/2024.csv`).
- **License:** Open Government Licence v3.0.
- **Cleaning & Split (`ml/reports/eda_summary.json`):**
  - Joined on `collision_index` and deduplicated per `(collision_index, vehicle_category)` for `two_wheeler`, `car`, `heavy_vehicle`; dropped `-1` unknown core codes.
  - **Train (`2023`):** **119,434** rows (`LOW`: 90,227 | `MEDIUM`: 27,329 | `HIGH`: 1,878; `33.9%` rural).
  - **Untouched Temporal Holdout Test (`2024`):** **115,155** rows (`LOW`: 85,715 | `MEDIUM`: 27,576 | `HIGH`: 1,864; `35.06%` rural).

---

## 3. Model Comparison, Baselines, Calibration & Held-Out Test Metrics

All metrics below are reproduced from `ml/artifacts/nhai_v1/metrics.json` and `ml/artifacts/stats19_aux_v1/metrics.json`.

### A. Primary NHAI Model (`nhai_v1.0.0`)
Model selection criterion (computed strictly inside `2013–2018` training via 5-fold spatial `StratifiedGroupKFold` grouped by 10 km highway block): `0.7 * spatial_group_cv_macro_f1 + 0.3 * spatial_group_cv_high_recall`.

| Model / Baseline | Spatial CV Macro F1 | Spatial CV HIGH Recall | Test Acc (2022–23) | Test Macro F1 (2022–23) | Test ROC-AUC (OvR) | Test HIGH Recall | Test Brier (Multiclass) | Top-Label ECE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Decision Tree** *(Selected by CV criterion)* | 0.3491 | **0.3493** | 0.3168 | 0.2737 | **0.5545** | 0.2078 | **0.6892** | **0.1090** |
| **Random Forest** | **0.3933** | 0.1890 | **0.4050** | **0.3418** | 0.5497 | 0.1818 | — | — |
| **XGBoost** | 0.3700 | 0.2547 | 0.3702 | 0.3264 | 0.5338 | **0.2468** | — | — |
| **Logistic Regression** | 0.3463 | 0.3047 | 0.3578 | 0.3078 | 0.5445 | 0.1948 | 0.6834 | — |
| *Baseline: Dummy Most Frequent* | — | — | 0.6099 | 0.2526 | — | 0.0000 | 0.7801 | 0.3901 |
| *Baseline: Dummy Stratified* | — | — | 0.4348 | 0.3147 | — | 0.0519 | — | 0.5652 |

**Decision Tree Temporal Holdout Per-Class & Fatal False-Negative Analysis (`n = 805`):**
- `LOW` (`n=491`): Precision `0.7417`, Recall `0.1813`, F1 `0.2913`
- `MEDIUM` (`n=237`): Precision `0.3043`, Recall `0.6329`, F1 `0.4110`
- `HIGH` / Fatal (`n=77`): Precision `0.0833`, Recall `0.2078`, F1 `0.1190`
- Confusion Matrix (`[LOW, MEDIUM, HIGH]` rows): `[[89, 287, 115], [26, 150, 61], [5, 56, 16]]`
- **Fatal False Negatives:** **61 / 77** fatal crashes missed (**79.22%** missed rate): `5` predicted `LOW`, `56` predicted `MEDIUM`, `16` true positive `HIGH`.

**Decision Tree Spatial Block Holdout (`8` held-out 10 km blocks, `385` rows):**
- Accuracy: `0.3636` | Macro F1: `0.3298` | ROC-AUC (OvR): `0.5716` | HIGH Recall: `0.3529`
- Multiclass Brier Score: `0.6668` | Top-Label ECE: `0.1287`
- **Fatal False Negatives:** **22 / 34** missed (**64.71%** missed rate).

### B. Auxiliary STATS19 Rural Speed-Severity Model (`stats19_aux_v1.0.0`)

| Model / Baseline | Spatial District CV Macro F1 | Spatial District CV HIGH Recall | Test Acc (2024) | Test Macro F1 (2024) | Test ROC-AUC (OvR) | Test KSI ROC-AUC | Test HIGH Recall | Test Brier | Top-Label ECE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Decision Tree** *(Selected)* | 0.3285 | **0.5977** | 0.4826 | 0.3253 | 0.6092 | 0.5922 | **0.6491** | 0.6247 | 0.1224 |
| **Random Forest** | **0.3705** | 0.4483 | **0.5576** | **0.3591** | 0.6308 | 0.6075 | 0.5494 | **0.5840** | 0.1091 |
| **XGBoost** | 0.3582 | 0.4785 | 0.5218 | 0.3468 | **0.6346** | **0.6102** | 0.5832 | 0.5987 | **0.0709** |
| *Baseline: Dummy Most Frequent* | — | — | 0.7443 | 0.2845 | — | — | — | — | — |
| *Baseline: Dummy Stratified* | — | — | 0.6181 | 0.3322 | — | — | — | — | — |

**STATS19 Decision Tree Fatal False Negatives & Spatial Holdout:**
- **Temporal Holdout (`2024`, `n = 115,155`):** **654 / 1,864** fatal crashes missed (**35.09%** missed rate: `367` predicted `LOW`, `287` predicted `MEDIUM`, `1,210` true positive).
- **Spatial District Holdout (`71` held-out UK districts, `24,478` rows):** Accuracy `0.4987`, Macro F1 `0.3243`, Weighted F1 `0.5715`, ROC-AUC `0.5958`, KSI ROC-AUC `0.5934`, KSI Recall `0.5731`, HIGH Recall `0.5169`, Brier `0.6082`, ECE `0.0643`, Fatal FN `171 / 354` missed (**48.31%** missed rate: `89` pred `LOW`, `82` pred `MEDIUM`).

---

## 4. Global Explainability (SHAP Top Features)

### NHAI Primary (`nhai_v1.0.0` Top Mean |SHAP| Features)
1. `num__hour` (`0.04000`) & `num__hour_cos` (`0.01734`) — time-of-day exposure
2. `cat__road_geometry_straight` (`0.03923`) — high-speed straight highway alignment vs. curves/grades
3. `cat__vehicle_category_heavy_vehicle` (`0.02602`) & `cat__vehicle_category_two_wheeler` (`0.01799`) — vehicle class vulnerability/mass effects
4. `num__day_of_week` (`0.01551`)
5. `cat__weather_fine` (`0.01316`) & `cat__weather_mist_fog` (`0.00818`)
6. `cat__road_feature_two_lane` (`0.00851`)

### UK STATS19 Auxiliary (`stats19_aux_v1.0.0` Top Mean |SHAP| Features)
1. **`num__speed_limit_kmh` (`0.07510`, HIGH-risk SHAP `0.11068`)** — dominant driver of fatal/serious severity
2. `cat__area_type_rural` (`0.02257`, HIGH-risk SHAP `0.03358`)
3. `cat__light_condition_daylight` (`0.02256`) & `num__hour_cos` (`0.01778`)
4. `cat__road_type_single_carriageway` (`0.01603`)
5. `cat__vehicle_category_car` (`0.01490`) & `cat__vehicle_category_two_wheeler` (`0.01172`)
6. `num__is_junction` (`0.01146`)

---

## 5. Intended Use, Prohibited Use, Calibration & Safety Gating (`P0.5`)

- **Autonomous Safety Gate (`ML_SAFETY_SCORING_ENABLED = False` by default):**
  - Because `nhai_v1.0.0` Decision Tree achieves temporal macro F1 (`0.2737`) **below** the `dummy_stratified` baseline (`0.3147`), exhibits high multiclass Brier error (`0.6892`) and top-label ECE (`0.1090`), and misses **79.22%** (`61/77`) of fatal crashes in held-out testing, `backend/app/config.py` disables autonomous ML influence on route/segment safety scoring by default.
  - Road risk assessment relies primarily on transparent deterministic geometry rules, OSM vehicle/access restrictions, live weather (Open-Meteo), and verified hazard reports until Indian highway models pass calibration and fatal-recall gates.
- **Transparent Uncertainty & OOD Response Contract (`ml/src/inference.py`):**
  - Uncalibrated confidence naming was removed: inference returns `max_class_probability`, `feature_completeness` (`known/4` core fields), `calibration_status` (`"uncalibrated_tree_probabilities"`), `test_ece`, `test_brier_score`, `ood_flags` (e.g., unseen category values or out-of-range inputs), and `is_experimental_advisory: true`.
  - **Insufficient Data Gate:** If fewer than 3 of the 4 core observable road/weather attributes (`area_type`, `road_feature`, `road_geometry`, `weather`) are known, `MLInferenceService.predict` returns `status="INSUFFICIENT_DATA"`, `ml_risk_tier="UNKNOWN"`, and `max_class_probability = 0.0`. Missing data never defaults to `LOW RISK`.
- **Prohibited Uses:**
  - Do NOT treat ML outputs as accident probability or collision risk guarantees.
  - Do NOT extrapolate `stats19_aux_v1.0.0` UK severity patterns as calibrated Indian highway forecasts without regional retraining and calibration.

---

## 6. Reproducible Training & Verification Commands

```powershell
# Reproduce primary NHAI training, spatial/temporal holdouts, baselines, calibration & SHAP artifacts
ml\.venv\Scripts\python.exe -m ml.src.train_nhai

# Reproduce auxiliary UK DfT STATS19 benchmark artifacts
ml\.venv\Scripts\python.exe -m ml.src.train_stats19

# Run ML validation & reproducibility tests
ml\.venv\Scripts\python.exe -m pytest ml\tests\ -v
```

All artifacts (`pipeline.joblib`, `metrics.json`, `metadata.json`) are versioned under `ml/artifacts/` and tested for leakage exclusion, determinism, calibration/OOD metadata, and unknown handling.
