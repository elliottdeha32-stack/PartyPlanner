from django.contrib import admin
from PartyPlanner.models import User, Event, Invitation, DateOption, DateVote, Item, ItemClaim

admin.site.register(User)
admin.site.register(Event)
admin.site.register(Invitation)
admin.site.register(DateOption)
admin.site.register(DateVote)
admin.site.register(Item)
admin.site.register(ItemClaim)
