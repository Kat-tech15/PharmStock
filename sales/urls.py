from django.urls import path
from . import views

urlpatterns = [
    path('', views.SaleListView.as_view(), name='sale_list'),
    path('new/', views.RecordSaleView.as_view(), name='record_sale'),
    path('summary/', views.DailySummaryView.as_view(), name='daily_summary'),
    path('<int:sale_id>/', views.SaleDetailView.as_view(), name='sale_detail'),
]