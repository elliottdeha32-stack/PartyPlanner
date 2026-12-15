from django.contrib.auth.hashers import check_password, make_password
from django.shortcuts import render, redirect
from PartyPlanner.logic import get_status_text
from PartyPlanner.models import User, Event, Invitation

def get_logged_user(request):
    if 'user_id' in request.session:
        users = User.objects.filter(id=request.session['user_id'])
        if len(users) == 1:
            return users[0]
    return None


def login_view(request):
    if request.method == 'POST':
        entered_username = request.POST.get('username', '')
        entered_password = request.POST.get('password', '')
        users = User.objects.filter(name=entered_username)
        if len(users) == 1 and check_password(entered_password, users[0].password):
            request.session['user_id'] = users[0].id
            return redirect('/welcome')
        else:
            template_values = {'error': 'Bad username or password.', 'username': entered_username}
            return render(request, 'login.html', template_values)
    else:
        return render(request, 'login.html')


def register_view(request):
    if request.method == 'POST':
        entered_username = request.POST.get('username', '').strip()
        entered_password = request.POST.get('password', '')
        confirm_password = request.POST.get('password_confirm', '')
        error = None
        if entered_username == '':
            error = 'Please choose a username.'
        elif len(entered_username) > 30:
            error = 'The username can be at most 30 characters.'
        elif entered_password == '':
            error = 'Please choose a password.'
        elif len(User.objects.filter(name=entered_username)) > 0:
            error = 'This username is already taken.'
        elif entered_password != confirm_password:
            error = 'The two passwords are different.'

        if error:
            template_values = {'error_message': error, 'username': entered_username}
            return render(request, 'register.html', template_values)
        else:
            new_user = User(name=entered_username, password=make_password(entered_password))
            new_user.save()
            request.session['user_id'] = new_user.id  
            return redirect('/welcome')
    else:
        return render(request, 'register.html')


def logout_view(request):
    if 'user_id' in request.session:
        del request.session['user_id']
    return render(request, 'logout.html')


def welcome_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')

    category = request.GET.get('category', '')
    invitations = []
    invitation_list = Invitation.objects.filter(event__organiser=user).select_related('event', 'event__organiser')
    if category != '':
        invitation_list = invitation_list.filter(event__category=category)
    for invitation in invitation_list.order_by('event__date'):
        invitations.append({'event': invitation.event, 'status': get_status_text(invitation), 'answer': invitation.status})

    organised_events = Event.objects.filter(organiser=user).order_by('date')

    template_values = {'user': user, 'invitations': invitations, 'organised_events': organised_events,
                       'categories': Event.CATEGORY_CHOICES[1:], 'category': category}
    return render(request, 'welcome.html', template_values)
