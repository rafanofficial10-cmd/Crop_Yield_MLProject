(function () {
    "use strict";

    const PALETTE = [
        "#14532d", "#16a34a", "#22c55e", "#4ade80", "#86efac",
        "#0f766e", "#14b8a6", "#65a30d", "#a3e635", "#15803d",
        "#6b7280"
    ];

    const charts = {};

    function formatNum(value, decimals = 2) {
        const n = Number(value);
        if (!Number.isFinite(n)) return "0";
        return n.toLocaleString("en-US", {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals
        });
    }

    function formatInt(value) {
        const n = Number(value);
        if (!Number.isFinite(n)) return "0";
        return Math.round(n).toLocaleString("en-US");
    }

    function escapeHtml(str) {
        return String(str ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function toggleEmpty(canvasId, isEmpty, message) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        const wrap = canvas.parentElement;
        let overlay = wrap.querySelector(".empty-chart-msg");
        if (isEmpty) {
            if (!overlay) {
                overlay = document.createElement("div");
                overlay.className = "empty-chart-msg";
                wrap.appendChild(overlay);
            }
            overlay.innerHTML = `<i class="bi bi-file-earmark-spreadsheet fs-2 mb-2 text-agri"></i><div>${escapeHtml(message)}</div>`;
        } else if (overlay) {
            overlay.remove();
        }
    }

    function upsertChart(id, config) {
        const canvas = document.getElementById(id);
        if (!canvas || typeof Chart === "undefined") return;
        if (charts[id]) {
            charts[id].data = config.data;
            charts[id].options = config.options;
            charts[id].update();
        } else {
            charts[id] = new Chart(canvas, config);
        }
    }

    function renderAllCharts(payload) {
        const available = payload.dataset_available && !payload.no_matches;
        const emptyText = payload.dataset_available
            ? "No records match your current filters."
            : "Upload or add your Kerala Crop Statistics CSV to render this chart.";

        // 1. Year-wise Productivity Line Chart
        const yearly = payload.charts?.yearly || { labels: [], values: [] };
        toggleEmpty("yearlyChart", !available || !yearly.labels.length, emptyText);
        upsertChart("yearlyChart", {
            type: "line",
            data: {
                labels: yearly.labels,
                datasets: [{
                    label: "Avg. Productivity",
                    data: yearly.values,
                    borderColor: "#14532d",
                    backgroundColor: "rgba(22, 163, 74, 0.14)",
                    borderWidth: 2.5,
                    tension: 0.25,
                    fill: true,
                    pointRadius: yearly.labels.length > 40 ? 2 : 3.5,
                    pointHoverRadius: 5,
                    pointBackgroundColor: "#16a34a"
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: { mode: "index", intersect: false }
                },
                scales: {
                    x: { grid: { display: false } },
                    y: { beginAtZero: false, grid: { color: "#e5eee8" } }
                }
            }
        });

        // 2. Crop-wise Productivity Bar Chart
        const crops = payload.charts?.crop_comparison || { labels: [], values: [] };
        toggleEmpty("cropChart", !available || !crops.labels.length, emptyText);
        upsertChart("cropChart", {
            type: "bar",
            data: {
                labels: crops.labels,
                datasets: [{
                    label: "Avg. Productivity",
                    data: crops.values,
                    backgroundColor: crops.labels.map((_, i) => PALETTE[i % (PALETTE.length - 1)]),
                    borderRadius: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: { grid: { display: false }, ticks: { maxRotation: 45, minRotation: 0 } },
                    y: { beginAtZero: true, grid: { color: "#e5eee8" } }
                }
            }
        });

        // 3. District-wise Production Chart
        const districts = payload.charts?.district_production || { labels: [], values: [] };
        toggleEmpty("districtChart", !available || !districts.labels.length, emptyText);
        upsertChart("districtChart", {
            type: "bar",
            data: {
                labels: districts.labels,
                datasets: [{
                    label: "Total Production",
                    data: districts.values,
                    backgroundColor: "#16a34a",
                    hoverBackgroundColor: "#14532d",
                    borderRadius: 6
                }]
            },
            options: {
                indexAxis: "y",
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: { beginAtZero: true, grid: { color: "#e5eee8" } },
                    y: { grid: { display: false } }
                }
            }
        });

        // 4. Crop Distribution Pie Chart
        const pie = payload.charts?.crop_distribution || { labels: [], values: [] };
        toggleEmpty("pieChart", !available || !pie.labels.length, emptyText);
        upsertChart("pieChart", {
            type: "pie",
            data: {
                labels: pie.labels,
                datasets: [{
                    data: pie.values,
                    backgroundColor: pie.labels.map((_, i) => PALETTE[i % PALETTE.length]),
                    borderColor: "#ffffff",
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: "right",
                        labels: { boxWidth: 12, font: { size: 11 } }
                    }
                }
            }
        });
    }

    function updateKpisAndTables(payload) {
        const kpis = payload.kpis || {};
        const setEl = (id, text) => {
            const el = document.getElementById(id);
            if (el) el.textContent = text;
        };

        if (!payload.dataset_available) {
            setEl("kpiRecords", "—");
            setEl("kpiDistricts", "—");
            setEl("kpiCrops", "—");
            setEl("kpiAvgProd", "—");
        } else {
            setEl("kpiRecords", formatInt(kpis.total_records));
            setEl("kpiDistricts", formatInt(kpis.total_districts));
            setEl("kpiCrops", formatInt(kpis.total_crops));
            setEl("kpiAvgProd", formatNum(kpis.avg_productivity, 2));
        }

        const topBody = document.getElementById("topCropsBody");
        if (topBody) {
            const rows = payload.analysis?.top_crops || [];
            if (!rows.length) {
                topBody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-4">No crop records available.</td></tr>`;
            } else {
                topBody.innerHTML = rows.map((r, i) => `
                    <tr>
                        <td><span class="rank-badge">${i + 1}</span></td>
                        <td class="fw-semibold">${escapeHtml(r.crop)}</td>
                        <td class="text-end fw-bold text-agri">${formatNum(r.avg_productivity, 2)}</td>
                        <td class="text-end text-muted">${formatInt(r.records)}</td>
                    </tr>
                `).join("");
            }
        }

        const lowBody = document.getElementById("lowestCropsBody");
        if (lowBody) {
            const rows = payload.analysis?.lowest_crops || [];
            if (!rows.length) {
                lowBody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-4">No crop records available.</td></tr>`;
            } else {
                lowBody.innerHTML = rows.map((r, i) => `
                    <tr>
                        <td><span class="rank-badge rank-badge-low">${i + 1}</span></td>
                        <td class="fw-semibold">${escapeHtml(r.crop)}</td>
                        <td class="text-end fw-bold">${formatNum(r.avg_productivity, 2)}</td>
                        <td class="text-end text-muted">${formatInt(r.records)}</td>
                    </tr>
                `).join("");
            }
        }

        const highCard = document.getElementById("highestDistrictBody");
        if (highCard) {
            const d = payload.analysis?.highest_district;
            if (!d) {
                highCard.innerHTML = `<div class="text-muted">Upload your CSV dataset to identify the highest productivity district.</div>`;
            } else {
                highCard.innerHTML = `
                    <div class="d-flex flex-wrap justify-content-between align-items-center gap-3">
                        <div>
                            <div class="kpi-label text-agri mb-1"><i class="bi bi-trophy-fill me-1"></i>Highest Productivity District</div>
                            <h3 class="mb-1 fw-bold">${escapeHtml(d.district)}</h3>
                            <div class="small text-muted">${formatInt(d.crop_count)} crop types · Total area ${formatNum(d.total_area, 2)}</div>
                        </div>
                        <div class="text-end">
                            <div class="kpi-label">Avg. Productivity</div>
                            <div class="display-6 fw-bold text-agri mb-0">${formatNum(d.avg_productivity, 2)}</div>
                        </div>
                    </div>
                `;
            }
        }

        const dcpBody = document.getElementById("districtCropBody");
        if (dcpBody) {
            const rows = payload.analysis?.district_crop_performance || [];
            if (!rows.length) {
                dcpBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-4">No district performance data available.</td></tr>`;
            } else {
                dcpBody.innerHTML = rows.map((r) => `
                    <tr>
                        <td class="fw-semibold">${escapeHtml(r.district)}</td>
                        <td><span class="badge bg-agri-soft fw-semibold">${escapeHtml(r.top_crop)}</span></td>
                        <td class="text-end fw-semibold text-agri">${formatNum(r.top_crop_productivity, 2)}</td>
                        <td class="text-end">${formatNum(r.district_avg_productivity, 2)}</td>
                        <td class="text-end text-muted">${formatInt(r.crop_count)}</td>
                    </tr>
                `).join("");
            }
        }
    }

    function initDashboardCharts(initialPayload, apiUrl) {
        if (!initialPayload) return;
        renderAllCharts(initialPayload);
        updateKpisAndTables(initialPayload);

        const filterForm = document.getElementById("dashboardFilterForm");
        if (!filterForm || !apiUrl) return;

        const statusEl = document.getElementById("filterStatus");
        let debounceTimer = null;

        async function applyFilters() {
            const params = new URLSearchParams(new FormData(filterForm));
            if (statusEl) statusEl.textContent = "Updating...";
            try {
                const res = await fetch(`${apiUrl}?${params.toString()}`, {
                    headers: { "X-Requested-With": "XMLHttpRequest" }
                });
                if (!res.ok) throw new Error("Failed to refresh dashboard data.");
                const data = await res.json();
                renderAllCharts(data);
                updateKpisAndTables(data);
                if (statusEl) statusEl.textContent = "";
                const newUrl = `${window.location.pathname}${params.toString() ? "?" + params.toString() : ""}`;
                window.history.replaceState({}, "", newUrl);
            } catch (err) {
                if (statusEl) statusEl.textContent = "Error loading filtered data.";
            }
        }

        filterForm.addEventListener("submit", function (e) {
            e.preventDefault();
            applyFilters();
        });

        filterForm.querySelectorAll("select").forEach((sel) => {
            sel.addEventListener("change", applyFilters);
        });

        const searchInput = filterForm.querySelector("input[name='q']");
        if (searchInput) {
            searchInput.addEventListener("input", function () {
                clearTimeout(debounceTimer);
                debounceTimer = setTimeout(applyFilters, 300);
            });
        }

        const resetBtn = document.getElementById("resetFiltersBtn");
        if (resetBtn) {
            resetBtn.addEventListener("click", function () {
                filterForm.reset();
                filterForm.querySelectorAll("select").forEach((s) => (s.value = ""));
                if (searchInput) searchInput.value = "";
                applyFilters();
            });
        }
    }

    window.CropDashboard = {
        initDashboardCharts,
        renderFeatureImportance(canvasId, items) {
            const canvas = document.getElementById(canvasId);
            if (!canvas || typeof Chart === "undefined" || !items?.length) return;
            new Chart(canvas, {
                type: "bar",
                data: {
                    labels: items.map((x) => x.name),
                    datasets: [{
                        label: "Importance (%)",
                        data: items.map((x) => x.value),
                        backgroundColor: ["#14532d", "#16a34a", "#22c55e", "#4ade80"],
                        borderRadius: 6
                    }]
                },
                options: {
                    indexAxis: "y",
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: {
                        x: { beginAtZero: true, max: 60, grid: { color: "#e5eee8" }, ticks: { callback: (v) => v + "%" } },
                        y: { grid: { display: false } }
                    }
                }
            });
        },
        renderScatter(canvasId, points) {
            const canvas = document.getElementById(canvasId);
            if (!canvas || typeof Chart === "undefined" || !points?.length) return;
            const maxVal = Math.max(...points.map((p) => Math.max(p.x, p.y)), 1);
            new Chart(canvas, {
                type: "scatter",
                data: {
                    datasets: [
                        {
                            label: "Actual vs Predicted",
                            data: points,
                            backgroundColor: "rgba(22, 163, 74, 0.55)",
                            borderColor: "#14532d",
                            pointRadius: 3.5
                        },
                        {
                            label: "Ideal Fit (y = x)",
                            type: "line",
                            data: [{ x: 0, y: 0 }, { x: maxVal, y: maxVal }],
                            borderColor: "#dc2626",
                            borderDash: [6, 4],
                            borderWidth: 1.5,
                            pointRadius: 0
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    scales: {
                        x: { title: { display: true, text: "Actual Productivity" }, grid: { color: "#e5eee8" } },
                        y: { title: { display: true, text: "Predicted Productivity" }, grid: { color: "#e5eee8" } }
                    }
                }
            });
        }
    };
})();
