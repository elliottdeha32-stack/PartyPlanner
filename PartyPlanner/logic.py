from PartyPlanner.models import Invitation


def waiting_list(event):
    # The guests on the waiting list: they accepted but have no spot yet.
    # The organiser never takes a spot, so they are left out.
    waiting = Invitation.objects.filter(event=event, status='accepted', confirmed=False)
    waiting = waiting.exclude(user=event.organiser)
    # First come, first served: whoever accepted first gets the next free spot.
    return waiting.order_by('accepted_at', 'id')


def confirmed_count(event):
    # How many spots are taken (the organiser does not count).
    confirmed = Invitation.objects.filter(event=event, status='accepted', confirmed=True)
    confirmed = confirmed.exclude(user=event.organiser)
    return confirmed.count()


def rebalance(event):
    # Gives every free spot to the next person on the waiting list.
    # A confirmed guest is never removed from their spot.
    free = event.max_guests - confirmed_count(event)
    for invitation in waiting_list(event):
        if free <= 0:
            break
        invitation.confirmed = True
        invitation.save()
        free = free - 1


def get_status_text(invitation):
    # The text shown to a guest about their own invitation.
    if invitation.status == 'invited':
        return 'No reply yet'
    if invitation.status == 'declined':
        return 'Declined'
    if invitation.user_id == invitation.event.organiser_id:
        return 'Attending (organiser, uses no spot)'
    if invitation.confirmed:
        return 'Confirmed'
    # Position on the waiting list: computed every time, never stored.
    ids = [i.id for i in waiting_list(invitation.event)]
    position = ids.index(invitation.id) + 1
    return 'Waiting list, position ' + str(position)
