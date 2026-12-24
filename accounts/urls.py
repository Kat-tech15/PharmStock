from django.urls import path
from . import views


urlpatterns = [
    path('login/', views.PharmacyLoginView.as_view(), name='login'),
    path('staff/', views.StaffListView.as_view(), name='staff_list'),
    path('staff/<int:user_id>/toggle/', views.ToggleStaffStatusView.as_view(), name='toggle_staff_status'),
    path('staff/<int:user_id>/reset-password/', views.ResetStaffPasswordView.as_view(), name='reset_staff_password'),
    path('staff/<int:user_id>/delete/', views.DeletePharmacistView.as_view(), name='delete_pharmacist'),
    path('pharmacies/', views.PharmacyOnboardingView.as_view(), name='pharmacy_onboarding'),
    path('pharmacies/<int:pharmacy_id>/toggle', views.TogglePharmacyStatusView.as_view(), name='toggle_pharmacy_status'),
]