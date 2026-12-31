# Crop Yield Predictor (Django + Random Forest)

A Django web application built around a pre-trained scikit-learn `RandomForestRegressor` (`crop_yield_model.pkl`) for Kerala Crop Statistics analysis and crop productivity prediction.

## Features
- **Authentication:** Register, Login, and Logout pages using Django auth.
- **Prediction Input & Output (`/predict/`, `/output/<id>/`):** Enter `Year`, `District`, `Crop`, and `Area` to predict `Productivity`, complete with per-tree ensemble stats (`min`, `median`, `max`, `std`) and feature importances.
- **Interactive Dashboard (`/dashboard/`):** Overview KPI cards, Year-wise trend, Crop-wise comparison, District-wise production, Crop distribution pie chart, Top/Lowest 10 crops, District-wise crop performance, and live Year/District/Crop/keyword filtering via Chart.js and Bootstrap 5.
- **Data Analysis (`/analysis/`):** Filtered deep-dive charts and rankings powered by Pandas.
- **Model Performance (`/model-performance/`):** Real R², MAE, MSE, RMSE metrics and Actual vs. Predicted scatter plot evaluated directly from `crop_yield_model.pkl`.
- **Prediction History (`/history/`):** Per-user saved predictions with search, year filter, view, and delete actions.

## Setup
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

## Dataset & Label Mapping
- Upload your Kerala Crop Statistics CSV directly on the Dashboard page (`/dashboard/`), or place it at `data/kerala_crop_statistics.csv`.
- District and Crop display names can be customized in `predictor/label_mappings.json` (auto-populated when uploading a text-labeled CSV).
