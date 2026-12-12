from django.urls import path

from . import dashboard_views as v

app_name = "certs"

urlpatterns = [
    path("", v.HomeView.as_view(), name="home"),
    path("project/new/", v.ProjectNewView.as_view(), name="project_new"),
    path("project/<int:pk>/", v.ProjectView.as_view(), name="project"),
    path("project/<int:pk>/step/<slug:step>/", v.StepView.as_view(), name="step"),
    path("project/<int:pk>/template/", v.project_template, name="project_template"),
    path("project/<int:pk>/settings/", v.project_settings, name="project_settings"),
    path("project/<int:pk>/excel/", v.project_excel, name="project_excel"),
    path("project/<int:pk>/rows/", v.project_rows, name="project_rows"),
    path("project/<int:pk>/row/<int:n>/edit/", v.project_row_edit, name="project_row_edit"),
    path("project/<int:pk>/activate/", v.project_activate, name="project_activate"),
    path("project/<int:pk>/status/", v.project_status, name="project_status"),
    path("project/<int:pk>/delete/", v.ProjectDeleteView.as_view(), name="project_delete"),
    path("project/<int:pk>/cert/<int:n>/revoke/", v.cert_revoke, name="cert_revoke"),
    path("project/<int:pk>/preview/<int:n>/", v.project_preview, name="project_preview"),
    path("project/<int:pk>/download/", v.project_download, name="project_download"),
    path("project/<int:pk>/download/<int:n>/<str:fmt>/", v.project_download_one, name="project_download_one"),
    path("templates/", v.TemplateListView.as_view(), name="templates"),
    path("templates/new/", v.TemplateFormView.as_view(), name="template_new"),
    path("templates/<int:pk>/edit/", v.TemplateFormView.as_view(), name="template_edit"),
    path("templates/<int:pk>/design/", v.TemplateDesignView.as_view(), name="template_design"),
    path("templates/<int:pk>/save/", v.template_save, name="template_save"),
    path("templates/<int:pk>/preview/", v.template_preview, name="template_preview"),
    path("templates/<int:pk>/duplicate/", v.template_duplicate, name="template_duplicate"),
    path("templates/<int:pk>/ready/", v.template_ready, name="template_ready"),
    path("templates/<int:pk>/delete/", v.TemplateDeleteView.as_view(), name="template_delete"),
    path("signers/", v.SignerListView.as_view(), name="signers"),
    path("signers/new/", v.SignerFormView.as_view(), name="signer_new"),
    path("signers/<int:pk>/edit/", v.SignerFormView.as_view(), name="signer_edit"),
    path("signers/<int:pk>/delete/", v.SignerDeleteView.as_view(), name="signer_delete"),
    path("stamps/", v.StampListView.as_view(), name="stamps"),
    path("stamps/new/", v.StampFormView.as_view(), name="stamp_new"),
    path("stamps/<int:pk>/edit/", v.StampFormView.as_view(), name="stamp_edit"),
    path("stamps/<int:pk>/delete/", v.StampDeleteView.as_view(), name="stamp_delete"),
]
