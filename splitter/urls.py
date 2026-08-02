from django.urls import path

from . import views

urlpatterns = [
    path("", views.start, name="start"),
    path("choose-pdf/", views.choose_pdf_path, name="choose_pdf"),
    path("jobs/<str:job_id>/", views.review, name="review"),
    path("jobs/<str:job_id>/status/", views.status, name="status"),
    path("jobs/<str:job_id>/generate/", views.generate, name="generate"),
    path("jobs/<str:job_id>/completed/", views.completed, name="completed"),
    path("jobs/<str:job_id>/reveal/", views.reveal, name="reveal"),
    path("jobs/<str:job_id>/thumbnails/<int:page_number>/", views.thumbnail, name="thumbnail"),
]
