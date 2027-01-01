from django.contrib import admin
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView
from matching import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    path("api/auth/register/", views.RegisterView.as_view(), name="register"),
    path("api/auth/token/", views.LoginView.as_view(), name="token"),
    path("api/auth/token/refresh/", views.RefreshView.as_view(), name="token-refresh"),
    path("api/auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("api/me/", views.MeView.as_view(), name="me"),
    path("api/analyses/", views.AnalysisListCreate.as_view(), name="analyses"),
    path("api/analyses/<uuid:pk>/", views.AnalysisDetail.as_view(), name="analysis-detail"),
    path("api/analyses/<uuid:pk>/retry/", views.AnalysisRetry.as_view(), name="analysis-retry"),
]
