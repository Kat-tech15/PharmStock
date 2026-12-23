from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.views import View
from .mixins import PharmacyRoleRequiredMixin, SuperAdminRequiredMixin
from .models import User, Pharmacy

ASSIGNABLE_ROLES = [
    ('PHARMACIST', 'Pharmacist')
]

class StaffListView(PharmacyRoleRequiredMixin, View):
    """List staff in owner's pharmacy and create new Pharmacist accounts."""
    allowed_roles = ['OWNER']
    
    def get(self, request):
        staff_members = User.objects.filter(
            pharmacy=request.user.pharmacy
        ).exclude(id=request.user.id).order_by('role', 'name')

        return render(request, 'accounts/staff_list.html', {
            'staff_members': staff_members,
            'role_choices': ASSIGNABLE_ROLES,
        })

    @transaction.atomic
    def post(self, request):
        username = request.POST.get('username', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        email = request.POST.get('email', '').strip()
        role = request.POST.get('role', 'PHARMACIST').strip()
        password = request.POST.get('password', '')

        valid_roles = {value for value, _ in ASSIGNABLE_ROLES}
        if role not in valid_roles:
            messages.error(request, "Owners can only assing Pharmacist roles.")
            return redirect('staff_list')
        
        if not username or not password:
            messages.error(request, "Username and password are required.")
         
        candidate = User(
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=email,
            role=role,
            pharmacy=request.user.pharmacy,
        )

        try:
            validate_password(password, user=candidate)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect('staff_list')

        try:
            User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                role=role,
                pharmacy=request.user.pharmacy,
                is_staff=False,
                is_superuser=False,
            )
        except IntergrityError:
            messages.error(request, f"Username '{username}' is already taken.")
            return redirect('staff_list')

        messages.success(request, f"Added {username} as {dict(ASSIGNABLE_ROLES)[role]}.")
        return redirect('staff_list')

class ToggleStaffStatusView(PharmacyRoleRequiredMixin, View):
    """Activate or deactivate a staff account inside owner's pharmacy."""
    allowed_roles = ['OWNER']

    @transaction.atomic
    def post(self, request, user_id):
        member = get_object_or_404(
            User,
            id=user_id,
            pharmacy=request.user.pharmacy,
            role__in=[value for value, _ in ASSIGNABLE_ROLES],
        )
        member.is_active = not member.is_active
        member.save(update_fields["is_active"])

        state = "activated" if member.is_active else "deactivated"
        messages.success(request, f"Account '{member.username}' {state}.")
        return redirect('staff_list')
        
class ResetStaffPasswordView(PharmacyRoleRequiredMixin, View):
    """Allow a pharmacy owner to reset a Pharmacist password."""
    allowed_roles = ["OWNER"]

    @transaction.atomic
    def post(self, request, user_id):
        member = get_object_or_404(
            User,
            id=user_id,
            pharmacy=request.user.pharmacy,
            role__in=[value for value, _ in ASSIGNABLE_ROLES],
        )

        new_password = request.POST.get("new_password", "")
        if not new_password:
            messages.error(request, "Enter a new password before resetting.")
            return redirect('staff_list')

        try:
            validate_password(new_password, user=member)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect('staff_list')

        member.set_password(new_password)
        member.save(update_fields['password'])

        messages.success(request, f"Password updated for '{member.username}'.")
        return redirect('staff_list')