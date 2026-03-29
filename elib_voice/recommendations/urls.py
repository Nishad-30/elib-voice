from django.urls import path
from .views import RecommendationsView, InvalidateCacheView

urlpatterns = [
    path("",           RecommendationsView.as_view(),  name="recommendations"),
    path("invalidate/",InvalidateCacheView.as_view(),  name="invalidate-cache"),
]
