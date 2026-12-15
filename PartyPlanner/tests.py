from datetime import date

from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.test import TestCase

from PartyPlanner.models import User, Event, Invitation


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
        self.assertEqual(sorted(u.name for u in ctx['confirmed']), ['a', 'org'])
        self.assertEqual([u.name for u in ctx['waiting']], ['b'])
        self.assertEqual([u.name for u in ctx['declined']], ['c'])
        self.assertEqual(ctx['spots_left'], 0)

    def test_non_invitee_cannot_view_and_get_does_not_respond(self):
        e = self.make_event(1, [self.a])
        self.login(self.b)
        self.assertRedirects(self.client.get('/event?id=%d' % e.id), '/welcome', fetch_redirect_response=False)
        self.login(self.a)
        self.client.get('/respond?id=%d&answer=accept' % e.id)
        self.assertEqual(Invitation.objects.get(event=e, user=self.a).status, 'invited')

    def test_welcome_lists_my_invitations(self):
        e = self.make_event(1, [self.a])
        self.login(self.a)
        names = [i['event'].name for i in self.client.get('/welcome').context['invitations']]
        self.assertEqual(names, ['E'])
        self.login(self.org)
        self.assertEqual(self.client.get('/welcome').context['invitations'], [])

    def test_duplicate_invitation_rejected(self):
        e = self.make_event(1, [self.a])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Invitation.objects.create(event=e, user=self.a)
