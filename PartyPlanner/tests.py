from datetime import date

from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.test import TestCase

from PartyPlanner.models import User, Event, Invitation, DateOption, Item, ItemClaim


def make_user(name):
    return User.objects.create(name=name, password=make_password('pw'))


class AuthTests(TestCase):
    def test_register_hashes_password_and_login(self):
        r = self.client.post('/register', {'username': 'ann', 'password': 'pw', 'password_check': 'pw'})
        self.assertRedirects(r, '/welcome', fetch_redirect_response=False)
        self.assertNotEqual(User.objects.get(name='ann').password, 'pw')
        self.client.get('/logout')
        r = self.client.post('/login', {'username': 'ann', 'password': 'pw'})
        self.assertRedirects(r, '/welcome', fetch_redirect_response=False)

    def test_duplicate_username_and_bad_login(self):
        make_user('ann')
        r = self.client.post('/register', {'username': 'ann', 'password': 'pw', 'password_check': 'pw'})
        self.assertContains(r, 'already taken')
        r = self.client.post('/login', {'username': 'ann', 'password': 'wrong'})
        self.assertContains(r, 'Bad username or password')

    def test_pages_require_login(self):
        for url in ['/welcome', '/create_event', '/event?id=1']:
            self.assertRedirects(self.client.get(url), '/login', fetch_redirect_response=False)


class EventTests(TestCase):
    def setUp(self):
        self.org = make_user('org')
        self.a, self.b, self.c = make_user('a'), make_user('b'), make_user('c')

    def login(self, user):
        s = self.client.session
        s['user_id'] = user.id
        s.save()

    def respond(self, user, event, answer):
        self.login(user)
        self.client.post('/respond', {'id': event.id, 'answer': answer})

    def status(self, user, event):
        self.login(user)
        return self.client.get('/event?id=%d' % event.id).context['status']

    def make_event(self, capacity, invitees):
        e = Event.objects.create(organiser=self.org, name='E', location='L', date=date(2020, 1, 1), max_guests=capacity)
        for u in invitees:
            Invitation.objects.create(event=e, user=u)
        return e

    def test_create_event_with_zero_capacity_past_date_and_self_invite(self):
        self.login(self.org)
        r = self.client.post('/create_event', {'name': 'P', 'location': 'Here', 'date': '2020-01-01',
                                               'max_guests': '0', 'invitees': 'a, a org'})
        self.assertEqual(r.status_code, 302)
        e = Event.objects.get(name='P')
        self.assertEqual(Invitation.objects.filter(event=e).count(), 2)

    def test_create_event_validation(self):
        self.login(self.org)
        r = self.client.post('/create_event', {'name': 'P', 'location': 'x', 'date': '2020-01-01',
                                               'max_guests': '-1', 'invitees': 'nobody'})
        self.assertContains(r, 'whole number, 0 or more')
        self.assertContains(r, 'nobody')
        self.assertFalse(Event.objects.exists())

    def test_queue_and_promotion(self):
        e = self.make_event(1, [self.a, self.b, self.c])
        self.respond(self.a, e, 'accept')
        self.respond(self.b, e, 'accept')
        self.respond(self.c, e, 'accept')
        self.assertEqual(self.status(self.a, e), 'Confirmed')
        self.assertEqual(self.status(self.b, e), 'Waiting list, position 1')
        self.assertEqual(self.status(self.c, e), 'Waiting list, position 2')
        self.respond(self.a, e, 'decline')
        self.assertEqual(self.status(self.b, e), 'Confirmed')
        self.assertEqual(self.status(self.c, e), 'Waiting list, position 1')
        # A declined guest who changes their mind goes to the back of the queue.
        self.respond(self.a, e, 'accept')
        self.assertEqual(self.status(self.a, e), 'Waiting list, position 2')

    def test_zero_capacity_means_waiting(self):
        e = self.make_event(0, [self.a])
        self.respond(self.a, e, 'accept')
        self.assertEqual(self.status(self.a, e), 'Waiting list, position 1')

    def test_organiser_overview(self):
        e = self.make_event(1, [self.a, self.b, self.c, self.org])
        self.respond(self.org, e, 'accept')
        self.respond(self.a, e, 'accept')
        self.respond(self.b, e, 'accept')
        self.respond(self.c, e, 'decline')
        self.login(self.org)
        ctx = self.client.get('/event?id=%d' % e.id).context
        self.assertEqual([r['user'].name for r in ctx['confirmed']], ['org', 'a'])
        self.assertEqual([r['user'].name for r in ctx['waiting']], ['b'])
        self.assertEqual([r['user'].name for r in ctx['declined']], ['c'])
        self.assertEqual(ctx['spots_left'], 0)

    def test_non_invitee_cannot_view_and_get_does_not_respond(self):
        e = self.make_event(1, [self.a])
        self.login(self.b)
        self.assertRedirects(self.client.get('/event?id=%d' % e.id), '/welcome', fetch_redirect_response=False)
        self.login(self.a)
        self.client.get('/respond?id=%d&answer=accept' % e.id)
        self.assertEqual(Invitation.objects.get(event=e, user=self.a).status, 'invited')

    def test_duplicate_invitation_rejected(self):
        e = self.make_event(1, [self.a])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Invitation.objects.create(event=e, user=self.a)


class BonusTests(TestCase):
    def setUp(self):
        self.org = make_user('org')
        self.a, self.b, self.c = make_user('a'), make_user('b'), make_user('c')

    def login(self, user):
        s = self.client.session
        s['user_id'] = user.id
        s.save()

    def post(self, user, url, data):
        self.login(user)
        return self.client.post(url, data)

    def make_event(self, capacity, invitees, **extra):
        e = Event.objects.create(organiser=self.org, name='E', location='L', date=date(2030, 1, 1),
                                 max_guests=capacity, **extra)
        for u in invitees:
            Invitation.objects.create(event=e, user=u)
        return e

    def status(self, user, event):
        self.login(user)
        return self.client.get('/event?id=%d' % event.id).context['status']

    def test_plus_ones_fill_spots_without_splitting_groups(self):
        e = self.make_event(3, [self.a, self.b, self.c], max_companions=2)
        self.post(self.a, '/respond', {'id': e.id, 'answer': 'accept', 'companions': '1'})
        self.post(self.b, '/respond', {'id': e.id, 'answer': 'accept', 'companions': '1'})
        self.post(self.c, '/respond', {'id': e.id, 'answer': 'accept', 'companions': '0'})
        self.assertEqual(self.status(self.a, e), 'Confirmed (you + 1)')
        self.assertEqual(self.status(self.b, e), 'Waiting list, position 1 (you + 1)')
        self.assertEqual(self.status(self.c, e), 'Confirmed')
        self.post(self.c, '/respond', {'id': e.id, 'answer': 'decline'})
        self.assertEqual(self.status(self.b, e), 'Waiting list, position 1 (you + 1)')  # needs 2, only 1 free
        self.post(self.a, '/respond', {'id': e.id, 'answer': 'decline'})
        self.assertEqual(self.status(self.b, e), 'Confirmed (you + 1)')
        self.post(self.b, '/respond', {'id': e.id, 'answer': 'companions', 'companions': '5'})
        self.assertEqual(Invitation.objects.get(event=e, user=self.b).companions, 1)

    def test_organiser_priority_decides_promotion(self):
        e = self.make_event(1, [self.a, self.b, self.c])
        for u in (self.a, self.b, self.c):
            self.post(u, '/respond', {'id': e.id, 'answer': 'accept'})
        inv = Invitation.objects.get(event=e, user=self.c)
        self.post(self.org, '/priority', {'id': e.id, 'invitation': inv.id, 'priority': '5'})
        self.post(self.a, '/respond', {'id': e.id, 'answer': 'decline'})
        self.assertEqual(self.status(self.c, e), 'Confirmed')
        self.assertEqual(self.status(self.b, e), 'Waiting list, position 1')

    def test_invite_later_and_withdraw_invitation(self):
        e = self.make_event(1, [self.a, self.b])
        self.post(self.a, '/respond', {'id': e.id, 'answer': 'accept'})
        self.post(self.b, '/respond', {'id': e.id, 'answer': 'accept'})
        self.post(self.org, '/invite', {'id': e.id, 'invitees': 'c a'})
        self.assertEqual(Invitation.objects.filter(event=e).count(), 3)
        inv = Invitation.objects.get(event=e, user=self.a)
        self.post(self.org, '/remove_invitation', {'id': e.id, 'invitation': inv.id})
        self.assertEqual(self.status(self.b, e), 'Confirmed')
        self.post(self.a, '/invite', {'id': e.id, 'invitees': 'c'})  # not the organiser: ignored
        self.assertEqual(Invitation.objects.filter(event=e).count(), 2)

    def test_date_poll(self):
        self.login(self.org)
        self.client.post('/create_event', {'name': 'P', 'location': 'x', 'max_guests': '2', 'invitees': 'a b',
                                           'proposed_dates': '2030-05-02 2030-05-01'})
        e = Event.objects.get(name='P')
        self.assertTrue(e.poll_open)
        d1, d2 = DateOption.objects.filter(event=e)
        self.post(self.a, '/vote', {'id': e.id, 'avail_%d' % d2.id: 'on'})
        self.post(self.b, '/vote', {'id': e.id, 'avail_%d' % d2.id: 'on', 'avail_%d' % d1.id: 'on'})
        self.login(self.org)
        ctx = self.client.get('/event?id=%d' % e.id).context
        self.assertEqual(ctx['best_poll_row']['option'], d2)
        self.post(self.a, '/finalise_date', {'id': e.id, 'option': d1.id})  # not the organiser: ignored
        self.assertTrue(Event.objects.get(id=e.id).poll_open)
        self.post(self.org, '/finalise_date', {'id': e.id, 'option': d2.id})
        e.refresh_from_db()
        self.assertFalse(e.poll_open)
        self.assertEqual(e.date, d2.date)

    def test_things_to_bring(self):
        e = self.make_event(2, [self.a, self.b])
        self.post(self.org, '/add_item', {'id': e.id, 'name': 'Cola', 'quantity': '6'})
        item = Item.objects.get(event=e)
        self.post(self.a, '/respond', {'id': e.id, 'answer': 'accept'})
        self.post(self.a, '/claim_item', {'item': item.id, 'quantity': '4'})
        self.post(self.b, '/claim_item', {'item': item.id, 'quantity': '1'})  # b has not accepted
        self.post(self.org, '/claim_item', {'item': item.id, 'quantity': '3'})  # only 2 left
        self.assertEqual(sum(c.quantity for c in ItemClaim.objects.filter(item=item)), 4)
        self.post(self.org, '/claim_item', {'item': item.id, 'quantity': '2'})
        self.login(self.a)
        row = self.client.get('/event?id=%d' % e.id).context['items'][0]
        self.assertEqual(row['remaining'], 0)

    def test_category_filter_description_and_ics(self):
        self.login(self.org)
        self.client.post('/create_event', {'name': 'Dinner', 'location': 'Brussels', 'date': '2030-03-04',
                                           'max_guests': '2', 'invitees': 'a', 'category': 'dinner',
                                           'description': 'Bring, hunger; ok'})
        self.client.post('/create_event', {'name': 'Run', 'location': 'Park', 'date': '2030-03-05',
                                           'max_guests': '2', 'invitees': 'a', 'category': 'sports'})
        self.login(self.a)
        names = [i['event'].name for i in self.client.get('/welcome?category=dinner').context['invitations']]
        self.assertEqual(names, ['Dinner'])
        e = Event.objects.get(name='Dinner')
        r = self.client.get('/event.ics?id=%d' % e.id)
        text = r.content.decode()
        self.assertEqual(r['Content-Type'], 'text/calendar; charset=utf-8')
        self.assertIn('DTSTART;VALUE=DATE:20300304', text)
        self.assertIn('SUMMARY:Dinner', text)
        self.assertIn('DESCRIPTION:Bring\\, hunger\\; ok', text)
        self.login(self.b)
        self.assertEqual(self.client.get('/event.ics?id=%d' % e.id).status_code, 302)

    def test_recurring_series_and_fairness(self):
        e = self.make_event(1, [self.a, self.b], recurrence='weekly')
        self.post(self.a, '/respond', {'id': e.id, 'answer': 'accept'})
        r = self.post(self.org, '/next_session', {'id': e.id})
        e2 = Event.objects.get(series_root=e)
        self.assertEqual(e2.date, date(2030, 1, 8))
        self.assertEqual(Invitation.objects.filter(event=e2).count(), 2)
        # a attended last time, so b goes first on the waiting list even though a accepted first.
        other = User.objects.create(name='d', password='x')
        Invitation.objects.create(event=e2, user=other)
        self.post(other, '/respond', {'id': e2.id, 'answer': 'accept'})
        self.post(self.a, '/respond', {'id': e2.id, 'answer': 'accept'})
        self.post(self.b, '/respond', {'id': e2.id, 'answer': 'accept'})
        self.assertEqual(self.status(other, e2), 'Confirmed')
        self.assertEqual(self.status(self.b, e2), 'Waiting list, position 1')
        self.assertEqual(self.status(self.a, e2), 'Waiting list, position 2')
        self.post(other, '/respond', {'id': e2.id, 'answer': 'decline'})
        self.assertEqual(self.status(self.b, e2), 'Confirmed')

    def test_reliability_statistics(self):
        e = self.make_event(1, [self.a])
        old = Event.objects.create(organiser=self.org, name='Old', location='L', date=date(2020, 1, 1), max_guests=1)
        Invitation.objects.create(event=old, user=self.a, status='accepted', confirmed=True, was_confirmed=True,
                                  withdrawals=1)
        Invitation.objects.create(event=Event.objects.create(organiser=self.org, name='Old2', location='L',
                                                             date=date(2020, 1, 2), max_guests=1), user=self.a)
        self.login(self.org)
        rows = self.client.get('/event?id=%d' % e.id).context['unanswered']
        self.assertIn('50% accepted, 50% unanswered', rows[0]['stats'])
        self.assertIn('withdrew after confirming 100%', rows[0]['stats'])
