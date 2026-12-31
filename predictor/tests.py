import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .analytics_service import _clear_caches
from .models import PredictionRecord

User = get_user_model()


class CropYieldFlowTests(TestCase):
    def test_unauthenticated_redirects_to_login(self):
        for name in ("input", "dashboard", "analysis", "model_performance", "history"):
            res = self.client.get(reverse(name))
            self.assertRedirects(res, f"{reverse('login')}?next={reverse(name)}")

    def test_register_and_login_pages_render(self):
        self.assertEqual(self.client.get(reverse("register")).status_code, 200)
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)

    def test_full_auth_and_prediction_flow(self):
        reg = self.client.post(
            reverse("register"),
            {
                "username": "farmer1",
                "email": "farmer1@example.com",
                "password1": "StrongPass#2026",
                "password2": "StrongPass#2026",
            },
        )
        self.assertRedirects(reg, reverse("login"))
        self.assertTrue(User.objects.filter(username="farmer1").exists())

        login_res = self.client.post(
            reverse("login"),
            {"username": "farmer1", "password": "StrongPass#2026"},
        )
        self.assertRedirects(login_res, reverse("input"))

        with patch(
            "predictor.views.predict_productivity",
            return_value={
                "prediction": 4105.06,
                "tree_min": 3200.0,
                "tree_max": 5100.0,
                "tree_median": 4050.0,
                "tree_std": 410.5,
            },
        ) as mock_pred:
            pred_res = self.client.post(
                reverse("input"),
                {"year": 2010, "district": 5, "crop": 10, "area": 1000},
            )
            mock_pred.assert_called_once_with(2010, 5, 10, 1000.0)

        record = PredictionRecord.objects.get()
        self.assertRedirects(pred_res, reverse("output", args=[record.pk]))

        out_res = self.client.get(reverse("output", args=[record.pk]))
        self.assertEqual(out_res.status_code, 200)
        self.assertContains(out_res, "4105.06")
        self.assertContains(out_res, "District 5")
        self.assertContains(out_res, "Crop 10")

        # Another user cannot view this record
        User.objects.create_user(username="other", password="OtherPass#2026")
        self.client.post(reverse("logout"))
        self.client.post(
            reverse("login"),
            {"username": "other", "password": "OtherPass#2026"},
        )
        self.assertEqual(self.client.get(reverse("output", args=[record.pk])).status_code, 404)

    def test_dashboard_pages_without_csv(self):
        User.objects.create_user(username="dashuser", password="DashPass#2026")
        self.client.force_login(User.objects.get(username="dashuser"))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with override_settings(
                DATA_DIR=tmp_path,
                DATASET_PATH=tmp_path / "missing.csv",
            ):
                _clear_caches()
                for name in ("dashboard", "analysis", "model_performance", "history"):
                    res = self.client.get(reverse(name))
                    self.assertEqual(res.status_code, 200)

                api_res = self.client.get(reverse("dashboard_data_api"))
                self.assertEqual(api_res.status_code, 200)
                self.assertFalse(api_res.json()["dataset_available"])

    def test_dashboard_upload_filter_and_model_eval(self):
        User.objects.create_user(username="csvuser", password="CsvPass#2026")
        self.client.force_login(User.objects.get(username="csvuser"))

        csv_body = (
            "Year,District,Crop,Area,Productivity,Production\n"
            "2018,Alappuzha,Rice,1000,2500,2500000\n"
            "2019,Thrissur,Rice,1500,2700,4050000\n"
            "2020,Thrissur,Coconut,2000,6000,12000000\n"
            "2021,Ernakulam,Pepper,bad,300,15000\n"
            "2022,Idukki,Tea,800,1800,1440000\n"
        ).encode("utf-8")

        class DummyModel:
            feature_names_in_ = ["Year", "District", "Crop", "Area"]
            feature_importances_ = [0.34, 0.05, 0.46, 0.15]
            estimators_ = []

            def predict(self, X):
                return [2600.0] * len(X)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with override_settings(
                DATA_DIR=tmp_path,
                DATASET_PATH=tmp_path / "kerala_crop_statistics.csv",
                LABEL_MAPPINGS_PATH=tmp_path / "label_mappings.json",
            ), patch("predictor.analytics_service.get_model", return_value=DummyModel()):
                _clear_caches()
                upload = SimpleUploadedFile("sample.csv", csv_body, content_type="text/csv")
                res = self.client.post(
                    reverse("upload_dataset"),
                    {"dataset_csv": upload},
                )
                self.assertRedirects(res, reverse("dashboard"))

                # Filtered API check
                api_res = self.client.get(
                    reverse("dashboard_data_api"),
                    {"district": "Thrissur"},
                )
                self.assertEqual(api_res.status_code, 200)
                data = api_res.json()
                self.assertTrue(data["dataset_available"])
                self.assertEqual(data["kpis"]["total_records"], 2)
                self.assertEqual(data["kpis"]["total_districts"], 1)
                self.assertEqual(data["kpis"]["total_crops"], 2)
                self.assertEqual(data["dataset_meta"]["dropped_rows"], 1)

                # Dashboard & model eval pages render with metrics
                dash_res = self.client.get(reverse("dashboard"))
                self.assertEqual(dash_res.status_code, 200)
                self.assertContains(dash_res, "Thrissur")

                eval_res = self.client.get(reverse("model_performance"))
                self.assertEqual(eval_res.status_code, 200)
                self.assertContains(eval_res, "Full dataset (4 rows)")
