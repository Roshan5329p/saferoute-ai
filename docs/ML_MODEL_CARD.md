# SafeRoute AI — ML Model Card & Honest Evaluation Report

**Phase:** 2 (Data Engineering & ML Engine)  
**Generated:** 2026-12-18  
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
   - **Strict Isolation:** Always tagged `is_auxiliary_cross_domain: true` and `domain: "uk_dft_stats19_2023_2024"` in metadata and API responses. Never presented as Indian crash statistics.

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

## 3. Model Comparison & Held-Out Test Metrics

### A. Primary NHAI Model (`nhai_v1.0.0`)
Model selection criterion (computed strictly inside `2013–2018` training via 5-fold spatial `StratifiedGroupKFold` grouped by 10 km highway block): `0.7 * spatial_group_cv_macro_f1 + 0.3 * spatial_group_cv_high_recall`.

| Model | Spatial CV Macro F1 | Spatial CV HIGH Recall | Test Accuracy (2022–23) | Test Macro F1 (2022–23) | Test ROC-AUC (OvR) | Test HIGH (Fatal) Recall |
|---|---:|---:|---:|---:|---:|---:|
| **Decision Tree** *(Selected by CV criterion)* | 0.3491 | **0.3493** | 0.3168 | 0.2737 | **0.5545** | 0.2078 |
| **Random Forest** | **0.3933** | 0.1890 | **0.4050** | **0.3418** | 0.5497 | 0.1818 |
| **XGBoost** | 0.3700 | 0.2547 | 0.3702 | 0.3264 | 0.5338 | **0.2468** |
| **Logistic Regression** | 0.3463 | 0.3047 | 0.3578 | 0.3078 | 0.5445 | 0.1948 |

**Decision Tree Test Per-Class Metrics (`n = 805`):**
- `LOW` (`n=491`): Precision `0.7417`, Recall `0.1813`, F1 `0.2913`
- `MEDIUM` (`n=237`): Precision `0.3043`, Recall `0.6329`, F1 `0.4110`
- `HIGH` (`n=77`): Precision `0.0833`, Recall `0.2078`, F1 `0.1190`
- Confusion Matrix (`[LOW, MEDIUM, HIGH]` rows): `[[89, 287, 115], [26, 150, 61], [5, 56, 16]]`

**Honest Interpretation:** When exact duplicates (~50% of raw rows) and post-crash leakage columns (`Causes_D`, `V2`) are properly removed and tested on future years (`2022–2023`), pre-crash observable attributes alone provide modest predictive signal (`Macro F1` 0.27–0.34, `ROC-AUC` 0.53–0.55). This reflects a real-world scientific constraint: crash severity on highways depends heavily on impact speed, seatbelt/helmet compliance, and driver behavior not observable before a trip. This directly justifies SafeRoute AI's multi-layer architecture combining ML severity signals with OSM road geometry rules, live Open-Meteo weather, HGV restrictions, and verified community hazards.

### B. Auxiliary STATS19 Rural Speed-Severity Model (`stats19_aux_v1.0.0`)

| Model | Spatial District CV Macro F1 | Spatial District CV HIGH Recall | Test Accuracy (2024) | Test Macro F1 (2024) | Test ROC-AUC (OvR) | Test KSI ROC-AUC | Test HIGH Recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Decision Tree** *(Selected)* | 0.3285 | **0.5977** | 0.4826 | 0.3253 | 0.6092 | 0.5922 | **0.6491** |
| **Random Forest** | **0.3705** | 0.4483 | **0.5576** | **0.3591** | 0.6308 | 0.6075 | 0.5494 |
| **XGBoost** | 0.3564 | 0.4769 | 0.5221 | 0.3468 | **0.6345** | **0.6102** | 0.5821 |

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

## 5. Insufficient Data & Responsible AI Guardrails

- **Insufficient Data Gate:** If fewer than 3 of the 4 core observable road/weather attributes (`area_type`, `road_feature`, `road_geometry`, `weather`) are known, `MLInferenceService.predict` returns `status="INSUFFICIENT_DATA"` and `ml_risk_tier="UNKNOWN"` (`confidence_score = 0.0`). Missing data never defaults to `LOW RISK`.
- **Single-Row Grounded Explanations:** `POST /ml/predict` computes live SHAP contributions on active input categories only and formats plain-English explanations strictly from actual request values.
- **Reproducibility:** All artifacts (`pipeline.joblib`, `metrics.json`, `metadata.json`) are versioned under `ml/artifacts/` and verified by `ml/tests/test_ml_pipeline.py`.
