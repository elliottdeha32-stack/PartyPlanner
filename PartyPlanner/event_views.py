from datetime import datetime, date, timedelta, timezone as dt_timezone
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.utils import timezone

from PartyPlanner.logic import (get_status_text, group_size, rebalance, reliability, waiting_order,
                                confirmed_places)
from PartyPlanner.models import User, Event, Invitation, DateOption, DateVote, Item, ItemClaim
from PartyPlanner.views import get_logged_user


def parse_int(text, minimum=0):
    try:
        value = int(text)
    except (TypeError, ValueError):
        return None
    if value < minimum:
        return None
    return value


def parse_usernames(text):
    usernames = []
    for part in text.replace(',', ' ').split():
        if part not in usernames:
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


def parse_dates(text):
    dates = []
    invalid = []
    for part in text.replace(',', ' ').split():
        try:
            parsed = datetime.strptime(part, '%Y-%m-%d').date()
        except ValueError:
            invalid.append(part)
            continue
        if parsed not in dates:
            dates.append(parsed)
    return sorted(dates), invalid


def back_to_event(event_id):
    return redirect('/event?id=' + str(event_id))


def get_organised_event(request, user):
    # Event given in the POST data, only if the logged user organises it.
    events = Event.objects.filter(id=request.POST.get('id', 0), organiser=user)
    if len(events) == 1:
        return events[0]
    return None


def create_event_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')

    base_values = {'user': user, 'categories': Event.CATEGORY_CHOICES[1:], 'recurrences': Event.RECURRENCE_CHOICES}
    if request.method != 'POST':
        return render(request, 'create_event.html', base_values)

    name = request.POST.get('name', '').strip()
    location = request.POST.get('location', '').strip()
    date_text = request.POST.get('date', '')
    max_guests_text = request.POST.get('max_guests', '')
    invitees_text = request.POST.get('invitees', '')
    description = request.POST.get('description', '').strip()
    category = request.POST.get('category', '')
    max_companions_text = request.POST.get('max_companions', '0') or '0'
    recurrence = request.POST.get('recurrence', 'none')
    proposed_text = request.POST.get('proposed_dates', '')

    errors = []

    if name == '':
        errors.append('Please give the event a name.')
    elif len(name) > 50:
        errors.append('The name can be at most 50 characters.')

    if location == '':
        errors.append('Please give a location.')
    elif len(location) > 50:
        errors.append('The location can be at most 50 characters.')

    proposed_dates, invalid_dates = parse_dates(proposed_text)
    if len(invalid_dates) > 0:
        errors.append('These proposed dates are not valid (use YYYY-MM-DD): ' + ', '.join(invalid_dates))

    event_date = None
    if len(proposed_dates) > 0:
        # A date poll: the date is decided later, the earliest proposal is used until then.
        event_date = proposed_dates[0]
    else:
        try:
            event_date = datetime.strptime(date_text, '%Y-%m-%d').date()
        except ValueError:
            errors.append('Date not valid.')
    if event_date is not None and event_date < date.today() and getattr(settings, 'BLOCK_PAST_DATES', False):
        errors.append('Date not valid: this date is in the past.')

    max_guests = parse_int(max_guests_text)
    if max_guests is None:
        errors.append('The maximum number of guests must be a whole number, 0 or more (0 is allowed).')

    max_companions = parse_int(max_companions_text)
    if max_companions is None:
        errors.append('The number of plus-ones per guest must be a whole number, 0 or more.')

    if category not in dict(Event.CATEGORY_CHOICES):
        errors.append('Unknown category.')
    if recurrence not in dict(Event.RECURRENCE_CHOICES):
        errors.append('Unknown recurrence.')

    invited_users, unknown = parse_usernames(invitees_text)
    if len(unknown) > 0:
        errors.append('These users do not exist: ' + ', '.join(unknown))

    if len(errors) > 0:
        base_values.update({'errors': errors, 'name': name, 'location': location, 'date': date_text,
                            'max_guests': max_guests_text, 'invitees': invitees_text, 'description': description,
                            'category': category, 'max_companions': max_companions_text, 'recurrence': recurrence,
                            'proposed_dates': proposed_text})
        return render(request, 'create_event.html', base_values)

    event = Event(organiser=user, name=name, location=location, date=event_date, max_guests=max_guests,
                  description=description, category=category, max_companions=max_companions,
                  recurrence=recurrence, poll_open=len(proposed_dates) > 0)
    event.save()
    for proposed in proposed_dates:
        DateOption.objects.create(event=event, date=proposed)
    for invited_user in invited_users:
        Invitation.objects.create(event=event, user=invited_user, status='invited')
    return back_to_event(event.id)


def build_overview(event):
    # Guests grouped for the organiser, with their reliability statistics.
    def row(invitation):
        return {'invitation': invitation, 'user': invitation.user, 'size': group_size(invitation),
                'stats': reliability(invitation.user, event)}

    invitations = list(Invitation.objects.filter(event=event).select_related('user', 'event').order_by('id'))
    organiser_rows = [row(i) for i in invitations if i.user_id == event.organiser_id and i.status == 'accepted']
    guests = [i for i in invitations if i.user_id != event.organiser_id]
    confirmed = [row(i) for i in guests if i.status == 'accepted' and i.confirmed]
    waiting_ids = [i.id for i in waiting_order(event)]
    waiting_by_id = {i.id: i for i in guests if i.id in waiting_ids}
    waiting = [row(waiting_by_id[i]) for i in waiting_ids]
    other_invitations = [i for i in invitations if i.user_id == event.organiser_id and i.status != 'accepted']
    declined = [row(i) for i in guests + other_invitations if i.status == 'declined']
    unanswered = [row(i) for i in guests + other_invitations if i.status == 'invited']
    used = sum(r['size'] for r in confirmed)
    return {'confirmed': organiser_rows + confirmed, 'waiting': waiting, 'declined': declined,
            'unanswered': unanswered, 'spots_left': max(event.max_guests - used, 0)}


def build_poll(event, user):
    options = list(DateOption.objects.filter(event=event))
    votes = DateVote.objects.filter(option__event=event).select_related('user')
    rows = []
    for option in options:
        option_votes = [v for v in votes if v.option_id == option.id]
        yes = [v.user for v in option_votes if v.available]
        mine = any(v.available for v in option_votes if v.user_id == user.id)
        rows.append({'option': option, 'yes_count': len(yes), 'yes_users': yes, 'mine': mine})
    best = None
    for r in rows:
        if r['yes_count'] > 0 and (best is None or r['yes_count'] > best['yes_count']):
            best = r
    return rows, best


def build_items(event, user):
    rows = []
    for item in Item.objects.filter(event=event):
        claims = list(ItemClaim.objects.filter(item=item).select_related('user'))
        claimed = sum(c.quantity for c in claims)
        mine = sum(c.quantity for c in claims if c.user_id == user.id)
        rows.append({'item': item, 'claims': claims, 'claimed': claimed, 'remaining': max(item.quantity - claimed, 0),
                     'mine': mine})
    return rows


def event_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')

    events = Event.objects.filter(id=request.GET.get('id', 0))
    if len(events) != 1:
        return redirect('/welcome')
    event = events[0]

    is_organiser = (event.organiser == user)
    my_invitations = Invitation.objects.filter(event=event, user=user)
    if not is_organiser and len(my_invitations) == 0:
        return redirect('/welcome')

    template_values = {'user': user, 'event': event, 'is_organiser': is_organiser,
                       'map_url': 'https://www.openstreetmap.org/search?query=' + quote(event.location),
                       'category_label': dict(Event.CATEGORY_CHOICES).get(event.category, '')}
    is_participant = is_organiser
    if len(my_invitations) == 1:
        invitation = my_invitations[0]
        template_values['invitation'] = invitation
        template_values['status'] = get_status_text(invitation)
        template_values['can_bring_companions'] = (event.max_companions > 0 and not is_organiser)
        template_values['companion_choices'] = range(event.max_companions + 1)
        is_participant = is_participant or invitation.status == 'accepted'

    if is_organiser:
        template_values.update(build_overview(event))
        template_values['all_invitations'] = Invitation.objects.filter(event=event).select_related('user').order_by('user__name')

    if DateOption.objects.filter(event=event).exists():
        poll_rows, best = build_poll(event, user)
        template_values['poll_rows'] = poll_rows
        template_values['best_poll_row'] = best

    template_values['items'] = build_items(event, user)
    template_values['can_claim'] = is_participant

    root_id = event.series_root_id or event.id
    if event.recurrence != 'none' or event.series_root_id is not None:
        series = Event.objects.filter(id=root_id) | Event.objects.filter(series_root_id=root_id)
        template_values['series'] = series.order_by('date')
    return render(request, 'event.html', template_values)


def respond_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    if request.method != 'POST':
        return redirect('/welcome')

    event_id = request.POST.get('id', 0)
    answer = request.POST.get('answer', '')
    invitations = Invitation.objects.filter(event_id=event_id, user=user).select_related('event')
    if len(invitations) != 1:
        return redirect('/welcome')
    invitation = invitations[0]
    event = invitation.event
    is_organiser = (event.organiser_id == user.id)

    companions = invitation.companions
    if 'companions' in request.POST and not is_organiser:
        wanted = parse_int(request.POST.get('companions'))
        if wanted is None or wanted > event.max_companions:
            messages.error(request, 'You can bring at most ' + str(event.max_companions) + ' additional people.')
            return back_to_event(event_id)
        companions = wanted

    if answer == 'accept' and invitation.status != 'accepted':
        invitation.status = 'accepted'
        invitation.accepted_at = timezone.now()
        invitation.confirmed = False
        invitation.companions = companions
        invitation.save()
        rebalance(event)
    elif answer == 'decline':
        if invitation.status == 'accepted' and invitation.confirmed and not is_organiser:
            invitation.withdrawals += 1
        invitation.status = 'declined'
        invitation.confirmed = False
        invitation.save()
        rebalance(event)
    elif answer == 'companions' and invitation.status == 'accepted' and not is_organiser:
        if companions != invitation.companions:
            invitation.companions = companions
            if invitation.confirmed:
                free = event.max_guests - confirmed_places(event, exclude=invitation)
                if 1 + companions > free:
                    # The bigger group no longer fits: it goes back on the waiting list.
                    invitation.confirmed = False
                    invitation.accepted_at = timezone.now()
            invitation.save()
            rebalance(event)
    return back_to_event(event_id)


def invite_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    event = get_organised_event(request, user) if request.method == 'POST' else None
    if event is None:
        return redirect('/welcome')

    users, unknown = parse_usernames(request.POST.get('invitees', ''))
    added = []
    for invited_user in users:
        if Invitation.objects.filter(event=event, user=invited_user).exists():
            messages.error(request, invited_user.name + ' is already invited.')
        else:
            Invitation.objects.create(event=event, user=invited_user, status='invited')
            added.append(invited_user.name)
    if len(unknown) > 0:
        messages.error(request, 'These users do not exist: ' + ', '.join(unknown))
    if len(added) > 0:
        messages.success(request, 'Invited: ' + ', '.join(added))
    return back_to_event(event.id)


def remove_invitation_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    event = get_organised_event(request, user) if request.method == 'POST' else None
    if event is None:
        return redirect('/welcome')

    invitations = Invitation.objects.filter(id=request.POST.get('invitation', 0), event=event)
    if len(invitations) == 1:
        invitations[0].delete()
        rebalance(event)
        messages.success(request, 'Invitation withdrawn.')
    return back_to_event(event.id)


def priority_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    event = get_organised_event(request, user) if request.method == 'POST' else None
    if event is None:
        return redirect('/welcome')

    invitations = Invitation.objects.filter(id=request.POST.get('invitation', 0), event=event)
    priority = parse_int(request.POST.get('priority'), minimum=-1000)
    if len(invitations) == 1 and priority is not None:
        invitations[0].priority = priority
        invitations[0].save()
    else:
        messages.error(request, 'The priority must be a whole number.')
    return back_to_event(event.id)


def vote_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    if request.method != 'POST':
        return redirect('/welcome')

    events = Event.objects.filter(id=request.POST.get('id', 0))
    if len(events) != 1:
        return redirect('/welcome')
    event = events[0]
    invited = Invitation.objects.filter(event=event, user=user).exists()
    if (event.organiser_id != user.id and not invited) or not event.poll_open:
        return redirect('/welcome')

    for option in DateOption.objects.filter(event=event):
        available = ('avail_' + str(option.id)) in request.POST
        DateVote.objects.update_or_create(option=option, user=user, defaults={'available': available})
    messages.success(request, 'Your availabilities were saved.')
    return back_to_event(event.id)


def finalise_date_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    event = get_organised_event(request, user) if request.method == 'POST' else None
    if event is None:
        return redirect('/welcome')

    options = DateOption.objects.filter(event=event, id=request.POST.get('option', 0))
    if event.poll_open and len(options) == 1:
        event.date = options[0].date
        event.poll_open = False
        event.save()
        messages.success(request, 'The date is now final.')
    return back_to_event(event.id)


def add_item_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    event = get_organised_event(request, user) if request.method == 'POST' else None
    if event is None:
        return redirect('/welcome')

    name = request.POST.get('name', '').strip()
    quantity = parse_int(request.POST.get('quantity'), minimum=1)
    if name == '' or len(name) > 50 or quantity is None:
        messages.error(request, 'Give the item a name (50 characters max) and a quantity of at least 1.')
    else:
        Item.objects.create(event=event, name=name, quantity=quantity)
    return back_to_event(event.id)


def delete_item_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    event = get_organised_event(request, user) if request.method == 'POST' else None
    if event is None:
        return redirect('/welcome')

    Item.objects.filter(event=event, id=request.POST.get('item', 0)).delete()
    return back_to_event(event.id)


def claim_item_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    if request.method != 'POST':
        return redirect('/welcome')

    items = Item.objects.filter(id=request.POST.get('item', 0)).select_related('event')
    if len(items) != 1:
        return redirect('/welcome')
    item = items[0]
    event = item.event
    accepted = Invitation.objects.filter(event=event, user=user, status='accepted').exists()
    if event.organiser_id != user.id and not accepted:
        return redirect('/welcome')

    quantity = parse_int(request.POST.get('quantity'))
    others = sum(c.quantity for c in ItemClaim.objects.filter(item=item).exclude(user=user))
    if quantity is None or quantity > item.quantity - others:
        messages.error(request, 'Please enter a whole number between 0 and ' + str(max(item.quantity - others, 0)) + '.')
    elif quantity == 0:
        ItemClaim.objects.filter(item=item, user=user).delete()
    else:
        ItemClaim.objects.update_or_create(item=item, user=user, defaults={'quantity': quantity})
    return back_to_event(event.id)


def next_session_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')
    event = get_organised_event(request, user) if request.method == 'POST' else None
    if event is None or (event.recurrence == 'none' and event.series_root_id is None):
        return redirect('/welcome')

    root_id = event.series_root_id or event.id
    members = Event.objects.filter(id=root_id) | Event.objects.filter(series_root_id=root_id)
    latest = max(m.date for m in members)
    new_event = Event.objects.create(
        organiser=event.organiser, name=event.name, location=event.location, date=latest + timedelta(days=7),
        max_guests=event.max_guests, description=event.description, category=event.category,
        max_companions=event.max_companions, recurrence=event.recurrence, series_root_id=root_id)
    for old in Invitation.objects.filter(event=event):
        Invitation.objects.create(event=new_event, user=old.user, priority=old.priority)
    for item in Item.objects.filter(event=event):
        Item.objects.create(event=new_event, name=item.name, quantity=item.quantity)
    return back_to_event(new_event.id)


def ics_escape(text):
    text = text.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
    return text.replace('\r\n', '\\n').replace('\n', '\\n')


def ics_view(request):
    user = get_logged_user(request)
    if user is None:
        return redirect('/login')

    events = Event.objects.filter(id=request.GET.get('id', 0))
    if len(events) != 1:
        return redirect('/welcome')
    event = events[0]
    if event.organiser_id != user.id and not Invitation.objects.filter(event=event, user=user).exists():
        return redirect('/welcome')

    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//PartyPlanner//Event Calendar//EN',
        'BEGIN:VEVENT',
        'UID:event-' + str(event.id) + '@partyplanner',
        'DTSTAMP:' + datetime.now(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ'),
        'DTSTART;VALUE=DATE:' + event.date.strftime('%Y%m%d'),
        'DTEND;VALUE=DATE:' + (event.date + timedelta(days=1)).strftime('%Y%m%d'),
        'SUMMARY:' + ics_escape(event.name),
        'LOCATION:' + ics_escape(event.location),
        'DESCRIPTION:' + ics_escape(event.description),
        'STATUS:' + ('TENTATIVE' if event.poll_open else 'CONFIRMED'),
        'END:VEVENT',
        'END:VCALENDAR',
    ]
    response = HttpResponse('\r\n'.join(lines) + '\r\n', content_type='text/calendar; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="event-' + str(event.id) + '.ics"'
    return response
