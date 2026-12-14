"""PartyPlanner URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/2.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path
from PartyPlanner.views import login_view, register_view, logout_view, welcome_view
from PartyPlanner.event_views import (create_event_view, event_view, respond_view, invite_view, remove_invitation_view,
                                      priority_view, vote_view, finalise_date_view, add_item_view, delete_item_view,
                                      claim_item_view, next_session_view, ics_view)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('login', login_view),
    path('register', register_view),
    path('logout', logout_view),
    path('welcome', welcome_view),
    path('create_event', create_event_view),
    path('event', event_view),
    path('respond', respond_view),
    path('invite', invite_view),
    path('remove_invitation', remove_invitation_view),
    path('priority', priority_view),
    path('vote', vote_view),
    path('finalise_date', finalise_date_view),
    path('add_item', add_item_view),
    path('delete_item', delete_item_view),
    path('claim_item', claim_item_view),
    path('next_session', next_session_view),
    path('event.ics', ics_view),
]
