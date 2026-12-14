from datetime import date

from django.db.models import Q

from PartyPlanner.models import Invitation


def group_size(invitation):
    return 1 + invitation.companions


def fairness_score(invitation):
    # For recurring events: how many earlier sessions of the series the guest was confirmed for.
    # The fewer, the higher the guest goes on the waiting list.
    event = invitation.event
    root_id = event.series_root_id or event.id
    if event.recurrence == 'none' and event.series_root_id is None:
        return 0
    previous = Invitation.objects.filter(user=invitation.user, confirmed=True, event__date__lt=event.date)
    previous = previous.filter(Q(event__series_root_id=root_id) | Q(event_id=root_id))
    return previous.count()


def waiting_order(event):
    # Accepted guests (organiser excluded) that are not confirmed, in waiting list order.
    waiting = Invitation.objects.filter(event=event, status='accepted', confirmed=False)
    waiting = waiting.exclude(user=event.organiser).select_related('event', 'user')
    return sorted(waiting, key=lambda i: (-i.priority, fairness_score(i), i.accepted_at, i.id))


def pick_groups(groups, free):
    # Chooses, among the waiting groups, the combination that maximises attendance without splitting a group.
    # On equal attendance, groups that are earlier in the waiting list are preferred.
    free = min(free, sum(group_size(g) for g in groups))
    if free <= 0:
        return []
    n = len(groups)
    best = [[0] * (free + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        size = group_size(groups[i])
        for c in range(free + 1):
            best[i][c] = best[i + 1][c]
            if size <= c:
                best[i][c] = max(best[i][c], size + best[i + 1][c - size])
    chosen = []
    c = free
    for i in range(n):
        size = group_size(groups[i])
        if size <= c and size + best[i + 1][c - size] == best[i][c]:
            chosen.append(groups[i])
            c -= size
    return chosen


def confirmed_places(event, exclude=None):
    used = 0
    confirmed = Invitation.objects.filter(event=event, status='accepted', confirmed=True)
    confirmed = confirmed.exclude(user=event.organiser)
    if exclude is not None:
        confirmed = confirmed.exclude(id=exclude.id)
    for invitation in confirmed:
        used += group_size(invitation)
    return used


def rebalance(event):
    # Fills the free places with guests from the waiting list. Confirmed guests are never bumped.
    free = event.max_guests - confirmed_places(event)
    for invitation in pick_groups(waiting_order(event), free):
        invitation.confirmed = True
        invitation.was_confirmed = True
        invitation.save()


def get_status_text(invitation):
    if invitation.status == 'invited':
        return 'No reply yet'
    if invitation.status == 'declined':
        return 'Declined'
    if invitation.user_id == invitation.event.organiser_id:
        return 'Attending (organiser, uses no spot)'
    extra = ''
    if invitation.companions > 0:
        extra = ' (you + ' + str(invitation.companions) + ')'
    if invitation.confirmed:
        return 'Confirmed' + extra
    position = [i.id for i in waiting_order(invitation.event)].index(invitation.id) + 1
    return 'Waiting list, position ' + str(position) + extra


def reliability(user, exclude_event):
    # Statistics based on the past events the user was invited to.
    invitations = Invitation.objects.filter(user=user, event__date__lt=date.today()).exclude(event=exclude_event)
    total = invitations.count()
    if total == 0:
        return 'No past invitations'
    accepted = invitations.filter(status='accepted').count()
    unanswered = invitations.filter(status='invited').count()
    text = (str(round(100 * accepted / total)) + '% accepted, ' + str(round(100 * unanswered / total)) +
            '% unanswered (' + str(total) + ' invitations)')
    confirmed_once = invitations.filter(was_confirmed=True).count()
    if confirmed_once > 0:
        withdrawals = sum(i.withdrawals for i in invitations)
        text += ', withdrew after confirming ' + str(round(100 * min(withdrawals, confirmed_once) / confirmed_once)) + '%'
    return text
