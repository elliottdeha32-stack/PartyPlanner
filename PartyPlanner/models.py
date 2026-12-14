from django.db import models
from django.utils import timezone


class User(models.Model):
    name = models.CharField(max_length=30, unique=True)
    password = models.CharField(max_length=128)  # Hashed with django.contrib.auth.hashers

    def __str__(self):
        return self.name


class Event(models.Model):
    CATEGORY_CHOICES = [
        ('', 'No category'),
        ('dinner', 'Dinner'),
        ('party', 'Party'),
        ('sports', 'Sports activity'),
        ('trip', 'Weekend trip'),
        ('other', 'Other'),
    ]
    RECURRENCE_CHOICES = [
        ('none', 'One-time event'),
        ('weekly', 'Weekly'),
    ]
    organiser = models.ForeignKey(User, on_delete=models.CASCADE)
    name = models.CharField(max_length=50)
    location = models.CharField(max_length=50)
    date = models.DateField()
    max_guests = models.PositiveIntegerField()  # Excluding the organiser
    description = models.TextField(blank=True, default='')
    category = models.CharField(max_length=10, choices=CATEGORY_CHOICES, blank=True, default='')
    max_companions = models.PositiveIntegerField(default=0)  # Plus-ones each guest may bring (0 = not allowed)
    poll_open = models.BooleanField(default=False)  # True while the date is still being chosen by a poll
    recurrence = models.CharField(max_length=10, choices=RECURRENCE_CHOICES, default='none')
    series_root = models.ForeignKey('self', null=True, blank=True, on_delete=models.CASCADE, related_name='series_members')

    def __str__(self):
        return "Event(" + str(self.id) + ", name=" + self.name + ")"


class Invitation(models.Model):
    STATUS_CHOICES = [
        ('invited', 'Invited'),  # No answer yet
        ('accepted', 'Accepted'),
        ('declined', 'Declined'),
    ]
    # An accepted invitation is either confirmed or on the waiting list. The waiting list is ordered by priority,
    # fairness (recurring events) and then acceptance time (see PartyPlanner/logic.py).
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='invited')
    accepted_at = models.DateTimeField(default=timezone.now)
    confirmed = models.BooleanField(default=False)
    companions = models.PositiveIntegerField(default=0)
    priority = models.IntegerField(default=0)  # Set by the organiser, higher goes first on the waiting list
    was_confirmed = models.BooleanField(default=False)
    withdrawals = models.PositiveIntegerField(default=0)  # Times the guest withdrew after being confirmed

    class Meta:
        unique_together = [('event', 'user')]

    def __str__(self):
        return "Invitation(" + str(self.id) + ", event=" + str(self.event_id) + ", user=" + self.user.name + ", status=" + self.status + ")"


class DateOption(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    date = models.DateField()

    class Meta:
        unique_together = [('event', 'date')]
        ordering = ['date']


class DateVote(models.Model):
    option = models.ForeignKey(DateOption, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    available = models.BooleanField(default=False)

    class Meta:
        unique_together = [('option', 'user')]


class Item(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    name = models.CharField(max_length=50)
    quantity = models.PositiveIntegerField()

    class Meta:
        ordering = ['id']


class ItemClaim(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField()

    class Meta:
        unique_together = [('item', 'user')]
