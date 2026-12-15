from django.contrib import admin
from django.urls import path
from PartyPlanner.views import login_view, register_view, logout_view, welcome_view
from PartyPlanner.event_views import create_event_view, event_view, respond_view

urlpatterns = [
    path('admin/', admin.site.urls),
    path('login', login_view),
    path('register', register_view),
    path('logout', logout_view),
    path('welcome', welcome_view),
    path('create_event', create_event_view),
    path('event', event_view),
    path('respond', respond_view),
]
