from django.urls import path

from . import views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("register/", views.register_view, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("predict/", views.input_view, name="input"),
    path("output/<int:record_id>/", views.output_view, name="output"),
    path("delete/<int:record_id>/", views.delete_record_view, name="delete_record"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("analysis/", views.analysis_view, name="analysis"),
    path("model-performance/", views.model_comparison_view, name="model_performance"),
    path("history/", views.history_view, name="history"),
    path("api/dashboard-data/", views.dashboard_data_api, name="dashboard_data_api"),
    path("dataset/upload/", views.upload_dataset_view, name="upload_dataset"),
]
