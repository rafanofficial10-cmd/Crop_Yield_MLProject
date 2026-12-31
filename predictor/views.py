from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .analytics_service import (
    build_dashboard_payload,
    evaluate_model_performance,
    save_uploaded_dataset,
)
from .forms import LoginForm, PredictionForm, RegisterForm
from .ml_service import (
    get_crop_label,
    get_district_label,
    get_model_info,
    predict_productivity,
)
from .models import PredictionRecord


def home_view(request):
    if request.user.is_authenticated:
        return redirect("input")
    return redirect("login")


def register_view(request):
    if request.user.is_authenticated:
        return redirect("input")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(
                request,
                f"Account created for {user.username}! Please log in to continue.",
            )
            return redirect("login")
    else:
        form = RegisterForm()

    return render(
        request,
        "predictor/register.html",
        {"form": form, "model_info": get_model_info()},
    )


def login_view(request):
    if request.user.is_authenticated:
        return redirect("input")

    if request.method == "POST":
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            next_url = request.POST.get("next") or request.GET.get("next") or ""
            if next_url and url_has_allowed_host_and_scheme(
                url=next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect("input")
    else:
        form = LoginForm(request)

    return render(
        request,
        "predictor/login.html",
        {
            "form": form,
            "next": request.GET.get("next", ""),
            "model_info": get_model_info(),
        },
    )


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect("login")


@login_required
def input_view(request):
    if request.method == "POST":
        form = PredictionForm(request.POST)
        if form.is_valid():
            year = form.cleaned_data["year"]
            district_code = form.cleaned_data["district"]
            crop_code = form.cleaned_data["crop"]
            area = form.cleaned_data["area"]

            try:
                result = predict_productivity(year, district_code, crop_code, area)
            except FileNotFoundError as exc:
                messages.error(request, str(exc))
            except Exception as exc:
                messages.error(request, f"Prediction failed: {exc}")
            else:
                record = PredictionRecord.objects.create(
                    user=request.user,
                    year=year,
                    district_code=district_code,
                    district_label=get_district_label(district_code),
                    crop_code=crop_code,
                    crop_label=get_crop_label(crop_code),
                    area=area,
                    predicted_productivity=result["prediction"],
                    tree_min=result["tree_min"],
                    tree_max=result["tree_max"],
                    tree_median=result["tree_median"],
                    tree_std=result["tree_std"],
                )
                return redirect("output", record_id=record.pk)
    else:
        form = PredictionForm()

    recent_predictions = PredictionRecord.objects.filter(user=request.user)[:8]
    return render(
        request,
        "predictor/input.html",
        {
            "form": form,
            "recent_predictions": recent_predictions,
            "model_info": get_model_info(),
        },
    )


@login_required
def output_view(request, record_id):
    record = get_object_or_404(PredictionRecord, pk=record_id, user=request.user)
    recent_predictions = (
        PredictionRecord.objects.filter(user=request.user)
        .exclude(pk=record.pk)[:5]
    )
    spread_pct = None
    if record.predicted_productivity > 0:
        spread_pct = round((record.tree_std / record.predicted_productivity) * 100, 1)

    return render(
        request,
        "predictor/output.html",
        {
            "record": record,
            "recent_predictions": recent_predictions,
            "model_info": get_model_info(),
            "spread_pct": spread_pct,
        },
    )


@login_required
@require_POST
def delete_record_view(request, record_id):
    record = get_object_or_404(PredictionRecord, pk=record_id, user=request.user)
    record.delete()
    messages.info(request, "Prediction record deleted.")

    next_url = request.POST.get("next") or ""
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect("input")


@login_required
def dashboard_view(request):
    year = request.GET.get("year", "").strip()
    district = request.GET.get("district", "").strip()
    crop = request.GET.get("crop", "").strip()
    q = request.GET.get("q", "").strip()

    payload = build_dashboard_payload(
        year_filter=year,
        district_filter=district,
        crop_filter=crop,
        search_query=q,
    )
    model_eval = evaluate_model_performance()
    recent_predictions = PredictionRecord.objects.filter(user=request.user)[:10]

    return render(
        request,
        "predictor/dashboard.html",
        {
            "dashboard": payload,
            "model_eval": model_eval,
            "model_info": get_model_info(),
            "recent_predictions": recent_predictions,
            "total_user_predictions": PredictionRecord.objects.filter(
                user=request.user
            ).count(),
        },
    )


@login_required
def analysis_view(request):
    year = request.GET.get("year", "").strip()
    district = request.GET.get("district", "").strip()
    crop = request.GET.get("crop", "").strip()
    q = request.GET.get("q", "").strip()

    payload = build_dashboard_payload(
        year_filter=year,
        district_filter=district,
        crop_filter=crop,
        search_query=q,
    )
    return render(
        request,
        "predictor/analysis.html",
        {
            "dashboard": payload,
            "model_info": get_model_info(),
        },
    )


@login_required
def model_comparison_view(request):
    model_eval = evaluate_model_performance()
    return render(
        request,
        "predictor/model_performance.html",
        {
            "model_eval": model_eval,
            "model_info": get_model_info(),
        },
    )


@login_required
def history_view(request):
    q = request.GET.get("q", "").strip()
    year = request.GET.get("year", "").strip()

    records = PredictionRecord.objects.filter(user=request.user)
    if year.isdigit():
        records = records.filter(year=int(year))
    if q:
        records = records.filter(
            Q(district_label__icontains=q) | Q(crop_label__icontains=q)
        )

    available_years = sorted(
        PredictionRecord.objects.filter(user=request.user)
        .values_list("year", flat=True)
        .distinct(),
        reverse=True,
    )

    return render(
        request,
        "predictor/history.html",
        {
            "records": records,
            "query": q,
            "selected_year": year,
            "available_years": available_years,
            "total_count": PredictionRecord.objects.filter(user=request.user).count(),
        },
    )


@login_required
def dashboard_data_api(request):
    payload = build_dashboard_payload(
        year_filter=request.GET.get("year", "").strip(),
        district_filter=request.GET.get("district", "").strip(),
        crop_filter=request.GET.get("crop", "").strip(),
        search_query=request.GET.get("q", "").strip(),
    )
    return JsonResponse(payload)


@login_required
@require_POST
def upload_dataset_view(request):
    uploaded = request.FILES.get("dataset_csv")
    if not uploaded:
        messages.error(request, "Please select a CSV file to upload.")
        return redirect("dashboard")

    try:
        summary = save_uploaded_dataset(uploaded)
    except Exception as exc:
        messages.error(request, f"Dataset upload failed: {exc}")
    else:
        messages.success(
            request,
            f"Loaded {summary['filename']} ({summary['rows']:,} valid rows, "
            f"{summary['districts']} districts, {summary['crops']} crops; "
            f"dropped {summary['dropped_rows']:,} invalid/missing rows).",
        )

    next_url = request.POST.get("next") or ""
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect("dashboard")
