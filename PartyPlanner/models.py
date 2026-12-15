from django.db import models
from django.utils import timezone


class User(models.Model):
    name = models.CharField(max_length=30, unique=True)  # Usernames must be unique
    password = models.CharField(max_length=128)  # Hashed with make_password, never the plain password

    def __str__(self):
        return self.name


class Event(models.Model):
    organiser = models.ForeignKey(User, on_delete=models.CASCADE)  # The user who created the event
    name = models.CharField(max_length=50)
    location = models.CharField(max_length=50)
    date = models.DateField()
    max_guests = models.PositiveIntegerField()  # Spots for guests, the organiser does not take one

    def __str__(self):
        return "Event(" + str(self.id) + ", name=" + self.name + ")"


class Invitation(models.Model):
    # One row per (event, invited user). It remembers the user's answer.
    STATUS_CHOICES = [
        ('invited', 'Invited'),  # No answer yet
        ('accepted', 'Accepted'),  # Wants to come: either confirmed, or on the waiting list
        ('declined', 'Declined'),
    ]
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='invited')
    accepted_at = models.DateTimeField(default=timezone.now)  # When the user (last) accepted
    confirmed = models.BooleanField(default=False)  # True = has a spot, False = on the waiting list

    class Meta:
        unique_together = [('event', 'user')]  # The same user cannot be invited twice to the same event

    def __str__(self):
        return "Invitation(" + str(self.id) + ", event=" + str(self.event_id) + ", user=" + self.user.name + ", status=" + self.status + ")"
