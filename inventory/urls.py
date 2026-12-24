from django.urls import path 
from . import views


urlpatterns = [
    path('', views.StockListView.as_view(), name='stock_list'),
    path('export/csv/', views.StockListCSVView.as_view(), name='stock_list_csv'),
        path('export/pdf/', views.StockListPDFView.as_view(), name='stock_list_pdf'),
    path('<int:medicine_id>/restock/', views.RestockMedicineView.as_view(), name='restock_medicine'),
    path('<int:medicine_id>/edit/', views.EditMedicineView.as_view(), name='edit_medicine'),
    path('<int:medicine_id>/delete/', views.DeleteMedicineView.as_view(), name='delete_medicine'),
    path('movements/', views.StockMovementListView.as_view(), name='stock_movements'),
]