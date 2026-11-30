
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.contrib.auth import get_user_model
from django.utils.text import slugify


class CustomSocialAccountAdapter(DefaultSocialAccountAdapter):

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)

        User = get_user_model()

        base_username = slugify(
            user.email.split('@')[0]
        ) or "twamevuser"

        username = base_username[:140]
        counter = 1

        while User.objects.filter(username=username).exists():
            suffix = str(counter)
            username = base_username[:150-len(suffix)] + suffix
            counter += 1

        user.username = username

        return user
