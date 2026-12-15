# Vibe-coded landing page. Completely separate from the rest of the app:
# to remove it, delete this file, templates/landing.html and the landing line in urls.py.
from django.shortcuts import render


def landing_view(request):
    return render(request, 'landing.html')
