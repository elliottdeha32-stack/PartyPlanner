from datetime import datetime

from django.shortcuts import render, redirect
from django.utils import timezone

from PartyPlanner.logic import get_status_text, rebalance, waiting_list, confirmed_count
from PartyPlanner.models import User, Event, Invitation
from PartyPlanner.views import get_logged_user


def parse_int(text, minimum=0):
    # Turns text like "5" into the number 5. Returns None if it is not a whole number or is too small.
    try:
        value = int(text)
    except (TypeError, ValueError):
        return None
    if value < minimum:
        return None
    return value


def parse_usernames(text):
    # Turns "bob, carla dan" into ([User bob, User carla, User dan], [names that do not exist]).
    usernames = []
    for part in text.replace(',', ' ').split():
        if part not in usernames:  # The same name typed twice is only kept once
            usernames.append(part)
    users = []
    unknown = []
    for username in usernames:
        found = User.objects.filter(name=username)
        if len(found) == 1:
            users.append(found[0])
        else:
            unknown.append(username)
    return users, unknown


def back_to_event(event_id):
    # Sends the browser back to the page of the event.
    return redirect('/event?id=' + str(event_id))


def create_event_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')

    # First visit: show the empty form.
    if request.method != 'POST':
        return render(request, 'create_event.html', {'user': user})

    # The form was submitted: read what was typed.
    name = request.POST.get('name', '').strip()
    location = request.POST.get('location', '').strip()
    date_text = request.POST.get('date', '')
    max_guests_text = request.POST.get('max_guests', '')
    invitees_text = request.POST.get('invitees', '')

    # Check everything and collect all the problems in a list.
    errors = []

    if name == '':
        errors.append('Please give the event a name.')
    elif len(name) > 50:
        errors.append('The name can be at most 50 characters.')

    if location == '':
        errors.append('Please give a location.')
    elif len(location) > 50:
        errors.append('The location can be at most 50 characters.')

    event_date = None
    try:
        event_date = datetime.strptime(date_text, '%Y-%m-%d').date()
    except ValueError:
        errors.append('Date not valid.')

    max_guests = parse_int(max_guests_text)
    if max_guests is None:
        errors.append('The maximum number of guests must be a whole number, 0 or more (0 is allowed).')

    invited_users, unknown = parse_usernames(invitees_text)
    if len(unknown) > 0:
        errors.append('These users do not exist: ' + ', '.join(unknown))

    # Problems: show the form again with the errors and what the user typed.
    if len(errors) > 0:
        template_values = {'user': user, 'errors': errors, 'name': name, 'location': location, 'date': date_text,
                           'max_guests': max_guests_text, 'invitees': invitees_text}
        return render(request, 'create_event.html', template_values)

    # No problems: save the event, then one invitation per invited user.
    event = Event(organiser=user, name=name, location=location, date=event_date, max_guests=max_guests)
    event.save()
    for invited_user in invited_users:
        Invitation.objects.create(event=event, user=invited_user, status='invited')
    return back_to_event(event.id)


def build_overview(event):
    # For the organiser: the guests sorted into four lists, and the number of free spots.
    invitations = Invitation.objects.filter(event=event).order_by('id')
    confirmed = []
    declined = []
    unanswered = []
    for invitation in invitations:
        if invitation.status == 'accepted' and invitation.confirmed:
            confirmed.append(invitation.user)
        elif invitation.status == 'accepted' and invitation.user == event.organiser:
            confirmed.append(invitation.user)  # The organiser invited themselves and accepted
        elif invitation.status == 'declined':
            declined.append(invitation.user)
        elif invitation.status == 'invited':
            unanswered.append(invitation.user)
    waiting = [invitation.user for invitation in waiting_list(event)]
    spots_left = max(event.max_guests - confirmed_count(event), 0)
    return {'confirmed': confirmed, 'waiting': waiting, 'declined': declined, 'unanswered': unanswered,
            'spots_left': spots_left}


def event_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')

    # Find the event whose id is in the URL: /event?id=3
    events = Event.objects.filter(id=request.GET.get('id', 0))
    if len(events) != 1:
        return redirect('/welcome')
    event = events[0]

    # Only the organiser and the invited users may see the page.
    is_organiser = (event.organiser == user)
    my_invitations = Invitation.objects.filter(event=event, user=user)
    if not is_organiser and len(my_invitations) == 0:
        return redirect('/welcome')

    template_values = {'user': user, 'event': event, 'is_organiser': is_organiser}

    # If the logged-in user is invited: show their status and the Accept / Decline buttons.
    if len(my_invitations) == 1:
        invitation = my_invitations[0]
        template_values['invitation'] = invitation
        template_values['status'] = get_status_text(invitation)

    # If the logged-in user is the organiser: show the overview.
    if is_organiser:
        template_values.update(build_overview(event))

    return render(request, 'event.html', template_values)


def respond_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    # Answers change the database, so they must come from the POST form.
    if request.method != 'POST':
        return redirect('/welcome')

    event_id = request.POST.get('id', 0)
    answer = request.POST.get('answer', '')

    # The invitation of the logged-in user for this event. No invitation: not invited, so no answer allowed.
    invitations = Invitation.objects.filter(event_id=event_id, user=user)
    if len(invitations) != 1:
        return redirect('/welcome')
    invitation = invitations[0]
    event = invitation.event

    if answer == 'accept' and invitation.status != 'accepted':
        # Accepting: go on the waiting list, then rebalance gives the spot if one is free.
        invitation.status = 'accepted'
        invitation.accepted_at = timezone.now()
        invitation.confirmed = False
        invitation.save()
        rebalance(event)
    elif answer == 'decline':
        # Declining or withdrawing: lose the spot (if any), which can then go to the waiting list.
        invitation.status = 'declined'
        invitation.confirmed = False
        invitation.save()
        rebalance(event)

    return back_to_event(event_id)
