import pytest
from django.contrib.auth.models import Group, Permission
from django.urls import reverse

GROUPS_URL = reverse("group-list")
PERMISSIONS_URL = reverse("permission-list")


def _group_detail(pk):
    return reverse("group-detail", args=[pk])


@pytest.fixture
def view_user_perm():
    return Permission.objects.get(content_type__app_label="users", codename="view_user")


@pytest.fixture
def group(view_user_perm):
    group = Group.objects.create(name="Office")
    group.permissions.add(view_user_perm)
    return group


# --- the permission catalogue ------------------------------------------------

@pytest.mark.django_db
def test_the_catalogue_rejects_anonymous(api_client):
    assert api_client.get(PERMISSIONS_URL).status_code == 401


@pytest.mark.django_db
def test_the_catalogue_rejects_a_non_staff_user(auth_client, user):
    assert auth_client(user).get(PERMISSIONS_URL).status_code == 403


@pytest.mark.django_db
def test_the_catalogue_is_open_to_any_staff_member(auth_client, make_staff):
    """Deliberately staff-only and nothing more: this list is what the group
    editor renders, and a name plus a codename gives away nothing that the
    admin forms do not already show."""
    assert auth_client(make_staff()).get(PERMISSIONS_URL).status_code == 200


@pytest.mark.django_db
def test_the_catalogue_hides_the_token_blacklist(auth_client, make_staff):
    """Those rights exist because simplejwt ships models, not because anybody
    should hand them out — tokens are blacklisted by the logout view."""
    response = auth_client(make_staff()).get(PERMISSIONS_URL)
    assert "token_blacklist" not in {row["app_label"] for row in response.data}


@pytest.mark.django_db
def test_the_catalogue_is_not_paginated(auth_client, make_staff):
    """The group editor needs every right at once to build its tree, so this
    one list is served whole on purpose."""
    response = auth_client(make_staff()).get(PERMISSIONS_URL)
    assert isinstance(response.data, list)
    assert len(response.data) == Permission.objects.exclude(
        content_type__app_label="token_blacklist",
    ).count()


@pytest.mark.django_db
def test_the_catalogue_is_read_only(auth_client, make_staff):
    staff = make_staff(superuser=True)
    assert auth_client(staff).post(PERMISSIONS_URL, {"name": "X"}).status_code == 405


# --- groups: the door ----------------------------------------------------------

@pytest.mark.django_db
def test_groups_reject_anonymous(api_client):
    assert api_client.get(GROUPS_URL).status_code == 401


@pytest.mark.django_db
def test_groups_reject_a_non_staff_user(auth_client, user):
    assert auth_client(user).get(GROUPS_URL).status_code == 403


@pytest.mark.django_db
def test_reading_groups_requires_the_view_right(auth_client, make_staff, group):
    """A group is a role: its name and the rights inside it describe how the
    school is run. This endpoint sat on plain ``DjangoModelPermissions``, which
    leaves GET unchecked, so every staff member could read the lot — the same
    gap that ``DjangoModelPermissionsWithView`` was written to close."""
    assert auth_client(make_staff()).get(GROUPS_URL).status_code == 403


@pytest.mark.django_db
def test_reading_groups_works_with_the_view_right(auth_client, make_staff, group):
    staff = make_staff("auth.view_group")
    response = auth_client(staff).get(GROUPS_URL)
    assert response.status_code == 200
    assert [row["id"] for row in response.data["results"]] == [group.pk]


@pytest.mark.django_db
def test_options_stays_open_without_the_view_right(auth_client, make_staff):
    """OPTIONS is left out of the map on purpose — the SPA reads field metadata
    from it before it knows which lists it may show."""
    assert auth_client(make_staff()).options(GROUPS_URL).status_code == 200


# --- groups: writing ---------------------------------------------------------------

@pytest.mark.django_db
def test_creating_a_group_requires_the_add_right(auth_client, make_staff):
    staff = make_staff("auth.view_group")
    response = auth_client(staff).post(GROUPS_URL, {"name": "Office"}, format="json")
    assert response.status_code == 403
    assert not Group.objects.filter(name="Office").exists()


@pytest.mark.django_db
def test_a_group_is_created_with_its_rights(auth_client, make_staff, view_user_perm):
    staff = make_staff("auth.view_group", "auth.add_group")
    response = auth_client(staff).post(
        GROUPS_URL, {"name": "Office", "permissions": [view_user_perm.pk]}, format="json",
    )
    assert response.status_code == 201
    assert list(Group.objects.get(name="Office").permissions.all()) == [view_user_perm]


@pytest.mark.django_db
def test_two_groups_cannot_share_a_name(auth_client, make_staff, group):
    staff = make_staff("auth.view_group", "auth.add_group")
    response = auth_client(staff).post(GROUPS_URL, {"name": "Office"}, format="json")
    assert response.status_code == 400
    assert "name" in response.data


@pytest.mark.django_db
def test_changing_a_group_requires_the_change_right(auth_client, make_staff, group):
    staff = make_staff("auth.view_group")
    response = auth_client(staff).patch(
        _group_detail(group.pk), {"permissions": []}, format="json",
    )
    assert response.status_code == 403
    assert group.permissions.exists()


@pytest.mark.django_db
def test_rights_can_be_taken_out_of_a_group(auth_client, make_staff, group):
    """Removing a right has to work as plainly as adding one: a role that can
    only ever grow is how a staff member ends up with everything."""
    staff = make_staff("auth.view_group", "auth.change_group")
    response = auth_client(staff).patch(
        _group_detail(group.pk), {"permissions": []}, format="json",
    )
    assert response.status_code == 200
    assert not group.permissions.exists()


@pytest.mark.django_db
def test_deleting_a_group_requires_the_delete_right(auth_client, make_staff, group):
    staff = make_staff("auth.view_group", "auth.change_group")
    assert auth_client(staff).delete(_group_detail(group.pk)).status_code == 403
    assert Group.objects.filter(pk=group.pk).exists()


@pytest.mark.django_db
def test_deleting_a_group_only_unassigns_its_members(
    auth_client, make_staff, group, make_user,
):
    """A group is a role, not a person: dropping it takes the rights away from
    whoever held it and leaves the accounts alone."""
    member = make_user(is_staff=True)
    member.groups.add(group)

    staff = make_staff("auth.view_group", "auth.delete_group")
    assert auth_client(staff).delete(_group_detail(group.pk)).status_code == 204

    member.refresh_from_db()
    assert not member.groups.exists()
    assert member.is_active is True


# --- what the group actually does ------------------------------------------------------

@pytest.mark.django_db
def test_a_right_granted_through_a_group_opens_the_endpoint(
    auth_client, make_staff, group, view_user_perm,
):
    """The point of the whole app: rights are handed out by group, and the
    permission classes read them through the group rather than only from the
    user's own list."""
    member = make_staff()
    assert auth_client(member).get(reverse("user-list")).status_code == 403

    member.groups.add(group)
    member = type(member).objects.get(pk=member.pk)  # drop the cached perms

    assert auth_client(member).get(reverse("user-list")).status_code == 200
