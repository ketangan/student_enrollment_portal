from django.urls import path
from core import views_ops
from core import views_visual_baselines
from core import views_design_system
from core.views_trial import trial_activation_view
from core.views_school_pricing import school_pricing_settings
from scheduling.views import feature_settings

urlpatterns = [
    path("design-system/", views_design_system.gallery, name="ops_design_system"),
    path("ui-baselines/", views_visual_baselines.index, name="ops_visual_baselines"),
    path("ui-baselines/<slug:run_id>/<str:filename>", views_visual_baselines.asset, name="ops_visual_baseline_asset"),
    path("", views_ops.ops_dashboard_view, name="ops_dashboard"),
    path("mocks/", views_ops.ops_mocks_view, name="ops_mocks"),
    path("mocks/templates/<slug:source_id>/", views_ops.ops_mock_template_detail_view, name="ops_mock_template_detail"),
    path("schools/", views_ops.ops_schools_list_view, name="ops_schools_list"),
    path("schools/new/", views_ops.ops_school_create_view, name="ops_school_create"),
    path("schools/<slug:slug>/", views_ops.ops_school_detail_view, name="ops_school_detail"),
    path("schools/<slug:slug>/access/", views_ops.ops_school_access, name="ops_school_access"),
    path("schools/<slug:slug>/access/workflows/", feature_settings, name="ops_school_workflows"),
    path("schools/<slug:slug>/email-delivery/", views_ops.ops_school_email_delivery, name="ops_school_email_delivery"),
    path("schools/<slug:slug>/pricing/", school_pricing_settings, name="ops_school_pricing"),
    path("schools/<slug:slug>/trial/start/", trial_activation_view, name="ops_trial_start"),
    path("schools/<slug:slug>/members/add/", views_ops.ops_school_member_add_view, name="ops_school_member_add"),
    path("schools/<slug:slug>/members/<int:user_id>/remove/", views_ops.ops_school_member_remove_view, name="ops_school_member_remove"),
    path("users/", views_ops.ops_users_list_view, name="ops_users_list"),
    path("users/new/", views_ops.ops_user_create_view, name="ops_user_create"),
    path("users/<int:user_id>/", views_ops.ops_user_detail_view, name="ops_user_detail"),
    path("users/<int:user_id>/toggle-active/", views_ops.ops_user_deactivate_view, name="ops_user_toggle_active"),
    path("users/<int:user_id>/reset-password/", views_ops.ops_user_reset_password_view, name="ops_user_reset_password"),
    path("submissions/", views_ops.ops_submissions_view, name="ops_submissions"),
    path("leads/", views_ops.ops_leads_view, name="ops_leads"),
    path("reports/", views_ops.ops_reports_view, name="ops_reports"),
    path("schools/<slug:slug>/demo-token/generate/", views_ops.ops_demo_token_generate_view, name="ops_demo_token_generate"),
    path("schools/<slug:slug>/demo-token/extend/", views_ops.ops_demo_token_extend_view, name="ops_demo_token_extend"),
    path("schools/<slug:slug>/convert/", views_ops.ops_school_convert_view, name="ops_school_convert"),
    path("schools/<slug:slug>/checklist/<str:item>/toggle/", views_ops.ops_checklist_toggle_view, name="ops_checklist_toggle"),
    path("schools/<slug:slug>/welcome-email/", views_ops.ops_school_welcome_email_view, name="ops_school_welcome_email"),
    path("schools/<slug:slug>/activity-tracking/toggle/", views_ops.ops_activity_tracking_toggle_view, name="ops_activity_tracking_toggle"),
    path("audit/", views_ops.ops_audit_log_view, name="ops_audit_log"),
    path("audit/errors/", views_ops.ops_errors_view, name="ops_errors"),
    path("audit/errors/<int:pk>/resolve/", views_ops.ops_error_resolve_view, name="ops_error_resolve"),
    path("audit/clicks/", views_ops.ops_audit_clicks_view, name="ops_audit_clicks"),
    path("audit/clicks/delete/", views_ops.ops_audit_clicks_delete_view, name="ops_audit_clicks_delete"),
    path("incidents/", views_ops.ops_incidents_list_view, name="ops_incidents_list"),
    path("incidents/new/", views_ops.ops_incident_create_view, name="ops_incident_create"),
    path("incidents/<int:pk>/", views_ops.ops_incident_detail_view, name="ops_incident_detail"),
    path("incidents/<int:pk>/edit/", views_ops.ops_incident_edit_view, name="ops_incident_edit"),
    path("diagnostics/", views_ops.ops_diagnostics_view, name="ops_diagnostics"),
    path("diagnostics/render-logs/", views_ops.ops_fetch_render_logs_view, name="ops_fetch_render_logs"),
]
