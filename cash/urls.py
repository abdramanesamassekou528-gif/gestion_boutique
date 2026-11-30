from django.urls import path

from . import views, web_views

app_name = "cash"

urlpatterns = [
    # API
    path("api/cash-sessions", views.SessionListCreate.as_view(), name="api_sessions"),
    path("api/cash-sessions/<int:pk>", views.SessionDetail.as_view(), name="api_session"),
    path("api/cash-sessions/<int:pk>/close", views.SessionClose.as_view(), name="api_close"),
    path("api/cash-sessions/<int:pk>/movements", views.SessionMovements.as_view(), name="api_movements"),
    path("api/cash-sessions/<int:pk>/discrepancy/approve", views.DiscrepancyApprove.as_view(), name="api_gap_approve"),
    path("api/cash-sessions/<int:pk>/discrepancy/reject", views.DiscrepancyReject.as_view(), name="api_gap_reject"),
    path("api/cash-sessions/<int:pk>/corrections", views.SessionCorrections.as_view(), name="api_corrections"),
    path("api/cash-corrections/<int:pk>/approve", views.CorrectionApprove.as_view(), name="api_corr_approve"),
    path("api/cash-corrections/<int:pk>/reject", views.CorrectionReject.as_view(), name="api_corr_reject"),
    # Pages HTML (mobile 360 px)
    path("caisse/", web_views.session_list, name="web_list"),
    path("caisse/<int:pk>/", web_views.session_detail, name="web_detail"),
]
