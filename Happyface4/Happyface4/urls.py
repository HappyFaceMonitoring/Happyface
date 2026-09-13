"""HappyFaceV4 URL Configuration

This module defines the top-level URL configuration of the Happyface
application. The ``urlpatterns`` list routes URLs to views; for the URL
dispatcher reference see https://docs.djangoproject.com/en/6.0/ref/urls/.

The home page (``""``) is served by :func:`Happyface4.views.home` and the status
categories by ``categories/<category>/`` via :func:`Happyface4.views.index`. In
addition, the urls of every registered analysis app are appended dynamically
(see :func:`Happyface4.utilities.get_Analyses_from_apps`). Media files are only
served from disk when ``DEBUG`` is set.
"""

# from django.contrib import admin
from django.urls import path, include, re_path
from django.apps import apps
from django.conf.urls.static import static
from django.conf import settings
from . import views, utilities
import importlib

urlpatterns = [
    # path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("categories/<str:category>/", views.index, name="index"),
]

for analysisConfig in utilities.get_Analyses_from_apps(apps):
    try:
        urls = importlib.import_module(analysisConfig.name + ".urls")
        urlpatterns.append(
            path(
                f"{analysisConfig.name}/",
                include(analysisConfig.module.urls.urlpatterns),
            )
        )
    except ModuleNotFoundError:
        pass
    except AttributeError:
        pass

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
